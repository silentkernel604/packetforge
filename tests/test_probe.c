#include <assert.h>
#include <string.h>
#include <linux/bpf.h>
#include <bpf/bpf_helpers.h>

static unsigned char frame[1600];
static int read_bytes(struct __sk_buff *s, unsigned off, void *dst, unsigned n)
{
    if (off + n > s->len) return -1;
    memcpy(dst, frame + off, n);
    return 0;
}
#define bpf_skb_load_bytes read_bytes
#define bpf_map_lookup_elem(map, key) (&test_counts)
static struct counts test_counts;
#include "../ebpf/packet_monitor.bpf.c"

int main(void)
{
    struct __sk_buff skb = {.len = 64};
    frame[12] = 8;
    frame[23] = 6;
    assert(observe(&skb) == 0);
    assert(test_counts.protocols[0] == 1 && test_counts.sizes[0] == 1);
    frame[23] = 1;
    assert(classify(&skb) == 2);
    frame[12] = 0x86;
    frame[13] = 0xdd;
    frame[20] = 58;
    assert(classify(&skb) == 2);
    frame[12] = 0x81;
    frame[13] = 0;
    frame[16] = 8;
    frame[27] = 17;
    assert(classify(&skb) == 1);
    frame[17] = 6;
    assert(classify(&skb) == 3);
    skb.len = 10;
    assert(classify(&skb) == 3);
    int edges[] = {64, 128, 256, 512, 1514};
    for (int i = 0; i < 5; i++) {
        assert(bucket(edges[i]) == i);
        assert(bucket(edges[i]+1) == i+1);
    }
}
