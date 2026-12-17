#include <linux/bpf.h>
#include <bpf/bpf_helpers.h>

/* Publish both directions together after acquiring the two XDP links. */
struct pair { __u32 index[2]; };
struct {
    __uint(type, BPF_MAP_TYPE_ARRAY);
    __uint(max_entries, 1);
    __type(key, __u32);
    __type(value, struct pair);
} endpoints SEC(".maps");

struct {
    __uint(type, BPF_MAP_TYPE_PERCPU_ARRAY);
    __uint(max_entries, 2);
    __type(key, __u32);
    __type(value, __u64);
} redirects SEC(".maps");

SEC("xdp")
int pf_forward(struct xdp_md *ctx)
{
    __u32 key = 0;
    struct pair *p = bpf_map_lookup_elem(&endpoints, &key);
    if (!p) return XDP_PASS;
    __u32 a = p->index[0], b = p->index[1];
    if (!a || !b || a == b) return XDP_PASS;

    __u32 dst;
    if (ctx->ingress_ifindex == a) {
        dst = b;
    } else if (ctx->ingress_ifindex == b) {
        dst = a;
        key = 1;
    } else {
        return XDP_PASS;
    }
    __u64 *count = bpf_map_lookup_elem(&redirects, &key);
    int action = bpf_redirect(dst, 0);
    /* Delivery is verified independently at the far endpoint. */
    if (count && action == XDP_REDIRECT) (*count)++;
    return action;
}
char LICENSE[] SEC("license") = "GPL";
