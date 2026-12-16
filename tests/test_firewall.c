#include <assert.h>
#include "../xdp/firewall.bpf.c"

int main(void)
{
    unsigned char frame[128] = {0};
    assert(classify(frame, frame+13) == INVALID);
    frame[12] = 8;
    frame[13] = 6;
    assert(classify(frame, frame+64) == ARP);
    frame[13] = 0;
    frame[14] = 0x45;
    frame[23] = 6;
    assert(classify(frame, frame+34) == TCP4);
    frame[23] = 17;
    assert(classify(frame, frame+34) == UDP4);
    frame[12] = 0x81;
    frame[16] = 0x86;
    frame[17] = 0xdd;
    frame[18] = 0x60;
    frame[24] = 58;
    assert(classify(frame, frame+58) == ICMP6);
    assert(classify(frame, frame+57) == INVALID);
    frame[24] = 0;
    assert(classify(frame, frame+58) == OTHER6);

    struct counter c = {0};
    struct decision block = {1, 1}, pass = {0, 0};
    assert(verdict(block, &c, 1) == XDP_DROP);
    assert(verdict(block, &c, 1) == XDP_DROP && c.hits == 2);
    assert(verdict(pass, &c, 2) == XDP_PASS && c.hits == 1 && c.generation == 2);
}
