#ifndef PACKETFORGE_FORWARDER_H
#define PACKETFORGE_FORWARDER_H
#include <stdatomic.h>
#include <stdbool.h>
#include <rte_ethdev.h>

#define MAX_BURST 256
#define BINS 6
struct counts {
    _Atomic uint64_t rx, rx_bytes, tx, tx_bytes, drops, sizes[BINS];
};
struct queue_count { _Atomic uint64_t packets; } __rte_cache_aligned;
extern struct queue_count polled[2][64];
struct worker {
    unsigned core, queue;
    struct counts direction[2];
} __rte_cache_aligned;

extern unsigned rxq, txq, burst;
extern uint16_t ports[2];
extern atomic_bool done;
int forward(void *arg);
void report(const struct worker *workers);
#endif
