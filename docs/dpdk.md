# Data Plane Development Kit (DPDK)

DPDK is a set of libraries and drivers for processing packets in user space. A typical application polls network queues, handles batches of packet buffers and returns buffers to a memory pool. Polling can reduce waiting time at high traffic rates while keeping CPU cores busy even when traffic is light.

## Build and test

From the repository root on Linux, install a C toolchain, pkg-config and the DPDK development libraries. The integration test also needs Python 3.9+, three available CPU cores and the PCAP poll mode driver. On Debian 13:

```sh
sudo apt install build-essential pkg-config libdpdk-dev librte-net-pcap25 python3
make dpdk
make test-dpdk
```

The [integration test](../tests/dpdk_pcap.py) creates two file-backed ports using the real DPDK PCAP driver. It disables PCI probing and huge pages, sends distinct synthetic Ethernet frames through both directions and checks output bytes, per-core totals, size bins and driver counts. It runs once with one queue pair per port and once with two. No physical interface is needed.

## How forwarding works

```text
Port A RX → poll mode driver → worker → TX burst → Port B
Port A TX ← TX burst ← worker ← poll mode driver ← Port B RX
```

[Startup](../dpdk/main.c) requires exactly two available DPDK ports. The main logical core handles reporting. Each [worker](../dpdk/forwarder.c) owns one TX queue on each port and polls RX queues numbered by its worker index, stepping by the TX queue count. For four RX and two TX queues, worker zero polls queues 0 and 2 while worker one polls 1 and 3. For multi-queue ports the forwarder requests the supported subset of IP and UDP RSS types. See the [queue validation rules](../benchmarks/README.md#receive-queue-validation). Actual traffic distribution depends on the driver and traffic mix.

The application passes frames unchanged, preserving MAC addresses. It uses standard mbufs and assumes standard MTU traffic. It does no routing, MAC learning, loop prevention or retransmission. Use two isolated lab segments without a return path. Keep management interfaces separate.

## Run on prepared lab ports

Use two devices already available to DPDK, with suitable driver permissions and memory configured. Replace the sample PCI addresses and core IDs with those assigned to your lab. The application does not bind devices or reserve huge pages for you.

```sh
./dpdk/packetforge-dpdk -l 0-2 -a 0000:03:00.0 -a 0000:03:00.1 -- \
    --rxq 2 --txq 2 --burst 32 --promisc
```

Arguments before the separator configure the DPDK Environment Abstraction Layer. Application settings follow it.

| Option | Default | Meaning |
| --- | --- | --- |
| --rxq | 1 | RX queues per port, 1 through 64 |
| --txq | 1 | TX queues per port, 1 through the RX count. Reserve one worker per TX queue plus a control core. |
| --burst | 32 | Maximum frames per poll, multiples of eight from 8 through 256 |
| --promisc | off | Request receipt of frames addressed to other MACs on both ports |

Hardware queue limits also apply. Each worker busy-polls its assigned queues. A fully utilized polling core can be idle in terms of traffic.

## Read the counters

[Statistics](../dpdk/statistics.c) print once per second and again after workers stop on Ctrl+C or SIGTERM. Software counts accumulate from startup. Active snapshots may span a burst.

- Each core reports received packets and bytes, TX packets and bytes accepted by the driver, and unsent frames freed immediately as drops. Driver acceptance does not guarantee delivery.
- The six receive size bins use the full mbuf packet length in bytes as presented by the driver. A stripped Ethernet FCS is excluded.
- NIC rows use DPDK ethdev statistics for packets, bytes, missed packets, errors and failed RX buffer allocations. These are driver totals and may include earlier activity. Unsupported fields may report zero. Virtual ports supply software counters.

See the [DPDK programmer’s guide](https://doc.dpdk.org/guides/prog_guide/) for memory pools, packet buffers and poll mode drivers.

## Effective RSS configuration

At startup each port logs the supported and requested RSS masks and the result of the driver query after port start. PacketForge supplies a key buffer sized for the driver and never publishes its contents. A failed query reports unknown rather than assuming the requested mask took effect.

The DPDK telemetry command `/packetforge/rss,0` reads port 0 metadata and polled packet totals. Substitute the other port ID as needed. The masks are a startup snapshot. The IPv4 and non-fragmented UDP/IPv4 flags describe the reported hash types. Input selection and queue placement also depend on the NIC and indirection table. PCAP tests exercise the telemetry path using explicit per-queue inputs and do not emulate a hardware hash.
