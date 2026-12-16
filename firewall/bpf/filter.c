#include <linux/bpf.h>
#include <bpf/bpf_helpers.h>

enum category {
    TCP4, UDP4, ICMP4, OTHER4, TCP6, UDP6, ICMP6, OTHER6,
    ARP, NONIP, INVALID, NCLASS
};

struct decision { __u8 slot, deny; };
struct policy { __u64 generation; struct decision table[NCLASS]; };
struct counter { __u64 generation, hits; };

/* A hash element replacement publishes a complete immutable policy. */
struct {
    __uint(type, BPF_MAP_TYPE_HASH);
    __uint(max_entries, 1);
    __type(key, __u32);
    __type(value, struct policy);
} policies SEC(".maps");

struct {
    __uint(type, BPF_MAP_TYPE_PERCPU_ARRAY);
    __uint(max_entries, NCLASS + 1);
    __type(key, __u32);
    __type(value, struct counter);
} counters SEC(".maps");

static __always_inline int classify(unsigned char *p, unsigned char *end)
{
    if (p + 14 > end) return INVALID;
    int type = p[12] * 256 + p[13];
    p += 14;
#pragma unroll
    for (int i = 0; i < 2; i++) {
        if (type != 0x8100 && type != 0x88a8) break;
        if (p + 4 > end) return INVALID;
        type = p[2] * 256 + p[3];
        p += 4;
    }
    if (type == 0x8100 || type == 0x88a8) return INVALID;
    if (type == 0x0806) return ARP;
    if (type == 0x0800) {
        if (p + 20 > end || p[0] >> 4 != 4) return INVALID;
        int len = (p[0] & 15) * 4;
        if (len < 20 || p + len > end) return INVALID;
        switch (p[9]) {
        case 6: return TCP4;
        case 17: return UDP4;
        case 1: return ICMP4;
        default: return OTHER4;
        }
    }
    if (type == 0x86dd) {
        if (p + 40 > end || p[0] >> 4 != 6) return INVALID;
        switch (p[6]) {
        case 6: return TCP6;
        case 17: return UDP6;
        case 58: return ICMP6;
        default: return OTHER6;
        }
    }
    return NONIP;
}

static __always_inline int verdict(struct decision d, struct counter *c, __u64 gen)
{
    if (c) {
        if (c->generation != gen) {
            c->hits = 0;
            c->generation = gen;
        }
        c->hits++;
    }
    return d.deny ? XDP_DROP : XDP_PASS;
}

SEC("xdp")
int filter_rx(struct xdp_md *ctx)
{
    __u32 key = 0;
    struct policy *policy = bpf_map_lookup_elem(&policies, &key);
    if (!policy) return XDP_PASS;
    __u32 i = classify((void *)(long)ctx->data, (void *)(long)ctx->data_end);
    if (i >= NCLASS) return XDP_DROP;
    struct decision d = policy->table[i];
    __u32 slot = d.slot;
    struct counter *c = bpf_map_lookup_elem(&counters, &slot);
    return verdict(d, c, policy->generation);
}
char LICENSE[] SEC("license") = "GPL";
