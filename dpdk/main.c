#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <rte_eal.h>
#include <rte_errno.h>
#include <rte_lcore.h>
#include "forwarder.h"

unsigned rxq = 1, txq = 1, burst = 32;
uint16_t ports[2];
atomic_bool done;
static struct worker workers[RTE_MAX_LCORE];
static volatile sig_atomic_t stopping;
static bool promisc;

static void stop(int sig)
{
    (void)sig;
    stopping = 1;
}

static bool options(int argc, char **argv)
{
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--promisc")) {
            promisc = true;
            continue;
        }
        unsigned *dest;
        if (!strcmp(argv[i], "--rxq")) dest = &rxq;
        else if (!strcmp(argv[i], "--txq")) dest = &txq;
        else if (!strcmp(argv[i], "--burst")) dest = &burst;
        else return false;
        if (++i == argc) return false;
        char *end;
        long value = strtol(argv[i], &end, 10);
        if (*end || value < 1 || value > (dest == &burst ? MAX_BURST : 64))
            return false;
        *dest = value;
    }
    return txq <= rxq && burst % 8 == 0;
}

static int configure(uint16_t port, struct rte_mempool *pool)
{
    struct rte_eth_dev_info info;
    struct rte_eth_conf config = {0};
    int rc = rte_eth_dev_info_get(port, &info);
    if (rc) return rc;
    if (rxq > info.max_rx_queues || txq > info.max_tx_queues)
        return -EINVAL;
    if (rxq > 1 && info.flow_type_rss_offloads & RTE_ETH_RSS_IP) {
        config.rxmode.mq_mode = RTE_ETH_MQ_RX_RSS;
        config.rx_adv_conf.rss_conf.rss_hf = info.flow_type_rss_offloads & RTE_ETH_RSS_IP;
    }
    rc = rte_eth_dev_configure(port, rxq, txq, &config);
    if (rc) return rc;
    uint16_t nr = 1024, nt = 1024;
    rc = rte_eth_dev_adjust_nb_rx_tx_desc(port, &nr, &nt);
    if (rc) return rc;
    if (nr > 2048 || nt > 2048) return -ENOTSUP;
    int socket = rte_eth_dev_socket_id(port);
    for (unsigned i = 0; i < rxq; i++) {
        rc = rte_eth_rx_queue_setup(port, i, nr, socket, NULL, pool);
        if (rc) return rc;
    }
    for (unsigned i = 0; i < txq; i++) {
        rc = rte_eth_tx_queue_setup(port, i, nt, socket, NULL);
        if (rc) return rc;
    }
    return rte_eth_dev_start(port);
}

int main(int argc, char **argv)
{
    int used = rte_eal_init(argc, argv);
    if (used < 0) return 1;
    int status = 1;
    unsigned started = 0, launched = 0;
    struct rte_mempool *pool = NULL;
    if (!options(argc-used, argv+used)) {
        fprintf(stderr, "Expected EAL options -- [--rxq 1..64] [--txq 1..rxq] "
                        "[--burst 8..256 in steps of 8] [--promisc]\n");
        goto out;
    }
    if (rte_eth_dev_count_avail() != 2 || rte_lcore_count() < txq+1) {
        fprintf(stderr, "Expose exactly two ports and at least %u lcores\n", txq+1);
        goto out;
    }
    signal(SIGINT, stop);
    signal(SIGTERM, stop);
    pool = rte_pktmbuf_pool_create("frames", 4096*(rxq+txq)+1024*txq-1, 128, 0,
                                   RTE_MBUF_DEFAULT_BUF_SIZE, rte_socket_id());
    if (!pool) {
        fprintf(stderr, "Buffer pool: %s\n", rte_strerror(rte_errno));
        goto out;
    }
    uint16_t port;
    RTE_ETH_FOREACH_DEV(port) {
        int rc = configure(port, pool);
        if (rc) {
            fprintf(stderr, "Port %u setup: %s\n", port, rte_strerror(-rc));
            goto out;
        }
        ports[started++] = port;
        if (promisc && rte_eth_promiscuous_enable(port)) {
            fprintf(stderr, "Cannot enable promiscuous mode on port %u\n", port);
            goto out;
        }
    }
    unsigned core;
    RTE_LCORE_FOREACH_WORKER(core) {
        struct worker *w = &workers[launched];
        w->core = core;
        w->queue = launched;
        if (rte_eal_remote_launch(forward, w, core)) {
            fprintf(stderr, "Worker launch failed on core %u\n", core);
            goto out;
        }
        if (++launched == txq) break;
    }
    printf("Forwarding %u <-> %u rxq=%u txq=%u burst=%u\n",ports[0],ports[1],rxq,txq,burst);
    fflush(stdout);
    while (!stopping) {
        rte_delay_us_sleep(1000000);
        if (!stopping) report(workers);
    }
    status = 0;
out:
    atomic_store(&done, true);
    rte_eal_mp_wait_lcore();
    if (!status) report(workers);
    for (unsigned i = 0; i < started; i++)
        rte_eth_dev_stop(ports[i]);
    RTE_ETH_FOREACH_DEV(port)
        rte_eth_dev_close(port);
    if (pool) rte_mempool_free(pool);
    rte_eal_cleanup();
    return status;
}
