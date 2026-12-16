#include <linux/bpf.h>
#include <bpf/bpf_helpers.h>

/* One map per attachment. Keep field order in sync with render_xdp. */
struct rx_counts {
    __u64 protocols[4], sizes[6], families[3], tags[3], bytes;
};

struct {
    __uint(type, BPF_MAP_TYPE_PERCPU_ARRAY);
    __uint(max_entries, 1);
    __type(key, __u32);
    __type(value, struct rx_counts);
} ingress SEC(".maps");

static __always_inline void account(unsigned char *data, unsigned char *end,
                                    struct rx_counts *c)
{
    __u32 len = end - data;
    int family = 2, proto = 3, tags = 0;
    int size = (len > 64) + (len > 128) + (len > 256) + (len > 512) + (len > 1514);
    c->bytes += len;
    c->sizes[size]++;

    if (data + 14 > end)
        goto count;
    int type = (data[12] << 8) | data[13];
    unsigned char *p = data + 14;
#pragma unroll
    for (int i = 0; i < 2; i++) {
        if (type != 0x8100 && type != 0x88a8)
            break;
        if (p + 4 > end)
            goto count;
        tags++;
        type = (p[2] << 8) | p[3];
        p += 4;
    }
    int next;
    if (type == 0x0800) {
        if (p + 20 > end || (p[0] >> 4) != 4 || (p[0] & 15) < 5)
            goto count;
        if (p + ((p[0] & 15) * 4) > end)
            goto count;
        family = 0;
        next = p[9];
    } else if (type == 0x86dd) {
        if (p + 40 > end || (p[0] >> 4) != 6)
            goto count;
        family = 1;
        next = p[6];
    } else {
        goto count;
    }
    if (next == 6) proto = 0;
    else if (next == 17) proto = 1;
    else if (next == (family ? 58 : 1)) proto = 2;
count:
    c->families[family]++;
    c->protocols[proto]++;
    c->tags[tags]++;
}

SEC("xdp")
int analyze(struct xdp_md *ctx)
{
    __u32 key = 0;
    struct rx_counts *c = bpf_map_lookup_elem(&ingress, &key);
    if (c)
        account((void *)(long)ctx->data, (void *)(long)ctx->data_end, c);
    return XDP_PASS;
}
char LICENSE[] SEC("license") = "GPL";
