#include "forwarder.h"

/* Only the owning worker writes. Publish totals once per burst. */
static inline void add(_Atomic uint64_t *value, uint64_t n)
{
    atomic_store_explicit(value, atomic_load_explicit(value, memory_order_relaxed) + n,
                          memory_order_relaxed);
}

static inline void transfer(struct worker *w, unsigned from, unsigned q)
{
    struct rte_mbuf *pkts[MAX_BURST];
    uint16_t n = rte_eth_rx_burst(ports[from], q, pkts, burst);
    if (!n) return;

    add(&polled[from][q].packets, n);
    uint64_t bytes = 0, bins[BINS] = {0};
    for (unsigned i = 0; i < n; i++) {
        uint32_t len = rte_pktmbuf_pkt_len(pkts[i]);
        bytes += len;
        bins[(len > 64) + (len > 128) + (len > 256) +
             (len > 512) + (len > 1514)]++;
    }
    uint16_t sent = rte_eth_tx_burst(ports[1-from], w->queue, pkts, n);
    /* The PMD now owns the accepted prefix. Only touch the remainder. */
    uint64_t unsent = 0;
    for (unsigned i = sent; i < n; i++) {
        unsent += rte_pktmbuf_pkt_len(pkts[i]);
        rte_pktmbuf_free(pkts[i]);
    }
    struct counts *c = &w->direction[from];
    add(&c->rx, n);
    add(&c->rx_bytes, bytes);
    add(&c->tx, sent);
    add(&c->tx_bytes, bytes - unsent);
    add(&c->drops, n - sent);
    for (unsigned i = 0; i < BINS; i++)
        if (bins[i]) add(&c->sizes[i], bins[i]);
}

int forward(void *arg)
{
    struct worker *w = arg;
    while (!atomic_load_explicit(&done, memory_order_relaxed)) {
        for (unsigned q = w->queue; q < rxq; q += txq) {
            transfer(w, 0, q);
            transfer(w, 1, q);
        }
    }
    return 0;
}
