#include <stdio.h>
#include <inttypes.h>
#include "forwarder.h"

void report(const struct worker *workers)
{
    puts("Cumulative counters since start");
    for (unsigned d = 0; d < 2; d++) {
        uint64_t bins[BINS] = {0};
        for (unsigned i = 0; i < txq; i++) {
            const struct counts *c = &workers[i].direction[d];
            printf("core=%u txq=%u %u->%u rx=%"PRIu64" rx_bytes=%"PRIu64
                   " tx=%"PRIu64" tx_bytes=%"PRIu64" drops=%"PRIu64"\n",
                   workers[i].core, i, ports[d], ports[1-d],
                   atomic_load(&c->rx), atomic_load(&c->rx_bytes),
                   atomic_load(&c->tx), atomic_load(&c->tx_bytes), atomic_load(&c->drops));
            for (unsigned j = 0; j < BINS; j++)
                bins[j] += atomic_load(&c->sizes[j]);
        }
        printf("port=%u sizes 0-64=%"PRIu64" 65-128=%"PRIu64" 129-256=%"PRIu64
               " 257-512=%"PRIu64" 513-1514=%"PRIu64" 1515+=%"PRIu64"\n",
               ports[d], bins[0], bins[1], bins[2], bins[3], bins[4], bins[5]);
        struct rte_eth_stats s;
        if (rte_eth_stats_get(ports[d], &s) != 0) {
            printf("port=%u NIC statistics unavailable\n", ports[d]);
            continue;
        }
        printf("NIC port=%u rx=%"PRIu64" tx=%"PRIu64" ibytes=%"PRIu64" obytes=%"PRIu64
               " missed=%"PRIu64" rx_errors=%"PRIu64" tx_errors=%"PRIu64" no_mbuf=%"PRIu64"\n",
               ports[d], s.ipackets, s.opackets, s.ibytes, s.obytes,
               s.imissed, s.ierrors, s.oerrors, s.rx_nombuf);
    }
    fflush(stdout);
}
