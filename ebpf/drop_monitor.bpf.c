// SPDX-License-Identifier: GPL-2.0
#include <linux/bpf.h>
#include <bpf/bpf_helpers.h>

/* Index 256 retains counts for subsystem-specific or future reason codes. */
struct histogram { __u64 bins[257]; };
struct {
    __uint(type, BPF_MAP_TYPE_PERCPU_ARRAY);
    __uint(max_entries, 1);
    __type(key, __u32);
    __type(value, struct histogram);
} drop_reasons SEC(".maps");

static __always_inline int record(__u32 reason)
{
    __u32 key = 0;
    struct histogram *h = bpf_map_lookup_elem(&drop_reasons, &key);
    if (h)
        h->bins[reason < 256 ? reason : 256]++;
    return 0;
}

/* Userspace selects exactly one verified tracefs field layout. */
#define REASON_AT(offset) \
    SEC("tracepoint/skb/kfree_skb") \
    int drop_##offset(__u32 *ctx) { return record(ctx[(offset) / 4]); }

REASON_AT(20)
REASON_AT(24)
REASON_AT(28)
REASON_AT(36)
char LICENSE[] SEC("license") = "GPL";
