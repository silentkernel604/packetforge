#include <assert.h>
#include "../xdp/packet_counter.bpf.c"

static void check(unsigned char *frame, int len, int family, int proto, int tags, int size)
{
    struct rx_counts c = {0};
    account(frame, frame + len, &c);
    assert(c.bytes == len && c.sizes[size] == 1);
    assert(c.families[family] == 1 && c.protocols[proto] == 1);
    assert(c.tags[tags] == 1);
}

int main(void)
{
    unsigned char f[1600] = {0};
    f[12] = 8;
    f[14] = 0x45;
    f[23] = 6;
    check(f, 64, 0, 0, 0, 0);
    check(f, 33, 2, 3, 0, 0);
    check(f, 10, 2, 3, 0, 0);
    f[12] = 0x81;
    f[14] = 0;
    f[16] = 0x86;
    f[17] = 0xdd;
    f[18] = 0x60;
    f[24] = 17;
    check(f, 128, 1, 1, 1, 1);
    check(f, 57, 2, 3, 1, 0);
    f[12] = 0x88;
    f[13] = 0xa8;
    f[16] = 0x81;
    f[17] = 0;
    f[20] = 8;
    f[22] = 0x45;
    f[31] = 1;
    check(f, 1600, 0, 2, 2, 5);
    check(f, 21, 2, 3, 1, 0);
    f[21] = 6;
    check(f, 512, 2, 3, 2, 3);
}
