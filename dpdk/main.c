#include <signal.h>
#include <inttypes.h>
#include <rte_telemetry.h>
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

struct queue_count polled[2][64];
static struct rss_info {
    uint64_t supported, requested, effective;
    int readback;
} rss[RTE_MAX_ETHPORTS];

static int rss_stats(const char *cmd, const char *params, struct rte_tel_data *data)
{
    (void)cmd;
    if (!params || !*params) return -EINVAL;
    char *end;
    unsigned long port = strtoul(params, &end, 10);
    if (*end || (port != ports[0] && port != ports[1])) return -EINVAL;
    unsigned dir = port == ports[1];
    const struct rss_info *r = &rss[port];
    rte_tel_data_start_dict(data);
    rte_tel_data_add_dict_int(data, "rxq", rxq);
    rte_tel_data_add_dict_int(data, "workers", txq);
    rte_tel_data_add_dict_uint(data, "supported", r->supported);
    rte_tel_data_add_dict_uint(data, "requested", r->requested);
    rte_tel_data_add_dict_int(data, "readback_rc", r->readback);
    if (!r->readback) {
        rte_tel_data_add_dict_uint(data, "effective", r->effective);
        rte_tel_data_add_dict_int(data, "udp4", !!(r->effective & RTE_ETH_RSS_NONFRAG_IPV4_UDP));
        rte_tel_data_add_dict_int(data, "ipv4", !!(r->effective & RTE_ETH_RSS_IPV4));
    }
    for (unsigned q = 0; q < rxq; q++) {
        char key[32];
        snprintf(key, sizeof(key), "rx_q%u_packets", q);
        rte_tel_data_add_dict_uint(data, key, atomic_load(&polled[dir][q].packets));
    }
    return 0;
}

static int configure(uint16_t port, struct rte_mempool *pool)
{
    struct rte_eth_dev_info info;
    struct rte_eth_conf config = {0};
    int rc = rte_eth_dev_info_get(port, &info);
    if (rc) return rc;
    if (rxq > info.max_rx_queues || txq > info.max_tx_queues)
        return -EINVAL;
    struct rss_info *r = &rss[port];
    r->supported = info.flow_type_rss_offloads;
    if (rxq > 1)
        r->requested = r->supported & (RTE_ETH_RSS_IP | RTE_ETH_RSS_UDP);
    if (r->requested) {
        config.rxmode.mq_mode = RTE_ETH_MQ_RX_RSS;
        config.rx_adv_conf.rss_conf.rss_hf = r->requested;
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
    rc = rte_eth_dev_start(port);
    if (rc) return rc;
    uint8_t key[UINT8_MAX];
    struct rte_eth_rss_conf actual = {
        .rss_key = key, .rss_key_len = info.hash_key_size
    };
    r->readback = rte_eth_dev_rss_hash_conf_get(port, &actual);
    printf("port=%u rxq=%u workers=%u RSS supported=%#"PRIx64" requested=%#"PRIx64,
           port, rxq, txq, r->supported, r->requested);
    if (r->readback) {
        printf(" effective=unknown rc=%d\n", r->readback);
    } else {
        r->effective = actual.rss_hf;
        printf(" effective=%#"PRIx64" udp4=%d ipv4=%d\n", r->effective,
               !!(r->effective & RTE_ETH_RSS_NONFRAG_IPV4_UDP),
               !!(r->effective & RTE_ETH_RSS_IPV4));
    }
    return 0;
}

int main(int argc, char **argv)
{
    if (argc == 2 && (!strcmp(argv[1], "--version") || !strcmp(argv[1], "version"))) {
        printf("PacketForge v%s (%s)\n", PF_VERSION, PF_COMMIT);
        return 0;
    }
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
    if (rte_telemetry_register_cmd("/packetforge/rss", rss_stats,
                                   "RSS and polled RX counters. Parameter: port ID") < 0)
        fprintf(stderr, "RSS telemetry unavailable\n");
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
