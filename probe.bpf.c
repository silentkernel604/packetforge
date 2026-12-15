#include <linux/bpf.h>
#include <bpf/bpf_helpers.h>

struct counts {
    __u64 protocols[4];
    __u64 sizes[6];
};

struct {
    __uint(type, BPF_MAP_TYPE_PERCPU_ARRAY);
    __uint(max_entries, 1);
    __type(key, __u32);
    __type(value, struct counts);
} traffic SEC(".maps");

static __always_inline int classify(struct __sk_buff *skb)
{
    __u8 type[2], proto;
    int off = 14;
    if (bpf_skb_load_bytes(skb, 12, type, 2))
        return 3;
#pragma unroll
    for (int i = 0; i < 2; i++) {
        if (!((type[0] == 0x81 && type[1] == 0) ||
              (type[0] == 0x88 && type[1] == 0xa8)))
            break;
        if (bpf_skb_load_bytes(skb, off + 2, type, 2))
            return 3;
        off += 4;
    }
    int v6 = type[0] == 0x86 && type[1] == 0xdd;
    if (!v6 && !(type[0] == 8 && type[1] == 0))
        return 3;
    if (bpf_skb_load_bytes(skb, off + (v6 ? 6 : 9), &proto, 1))
        return 3;
    if (proto == 6) return 0;
    if (proto == 17) return 1;
    if (proto == (v6 ? 58 : 1)) return 2;
    return 3;
}

static __always_inline int bucket(__u32 n)
{
    return (n > 64) + (n > 128) + (n > 256) + (n > 512) + (n > 1514);
}

SEC("socket")
int observe(struct __sk_buff *skb)
{
    __u32 key = 0;
    struct counts *c = bpf_map_lookup_elem(&traffic, &key);
    if (c) {
        int p = classify(skb);
        if ((__u32)p < 4)
            __sync_fetch_and_add(&c->protocols[p], 1);
        int b = bucket(skb->len);
        if ((__u32)b < 6)
            __sync_fetch_and_add(&c->sizes[b], 1);
    }
    // Discard the observer's copy only. No packets queue in userspace.
    return 0;
}
char LICENSE[] SEC("license") = "GPL";
