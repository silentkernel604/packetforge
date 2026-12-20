# Reading the output

When throughput through a Linux box drops, the loss is usually in one of a few places. This page goes through them in the order a received packet meets them, with the counter PacketForge shows for each and what to check when it moves.

```text
NIC / cloud vNIC ──► RX queue ──► IRQ on a core ──► softirq (NET_RX) ──► backlog ──► netfilter, routing, socket
```

Start with the findings at the end of a `run`. They point at the stage; the sections below say what to look at next. Counters overlap: one lost packet can move several of them, so never add them up.

## Before the kernel: the NIC and the cloud

| Counter | Where | Meaning |
| --- | --- | --- |
| `rx_missed_errors`, `rx_fifo_errors`, `rx_over_errors` | interface | The NIC had no free receive buffer. The host didn't empty the ring fast enough. |
| `ethtool:` + a name with *drop*, *discard*, *miss*, *no_buf*, *out_of_buffer* | driver | The driver's own loss counters. Names vary by driver. |
| `ethtool:bw_in_allowance_exceeded`, `pps_allowance_exceeded`, `conntrack_allowance_exceeded` | AWS ENA | The cloud shaped the traffic before the VM saw it: the instance's bandwidth, packet rate or connection limit. |

**If these move:** compare the throughput with the instance type's documented limits. Check the ring size (`ethtool -g`, also in `packetforge inspect`) and whether the core serving that queue is saturated (below). GCP's gVNIC doesn't report cloud shaping; there, a steady ceiling that matches the machine type's egress limit is the sign.

## RX queues and interrupts

A multi-queue NIC hashes each flow (RSS) onto one queue, and each queue's interrupt is served by one core. **One TCP flow always lands on one queue and one core.** So does all traffic, if the NIC has one queue.

| Shown as | Meaning |
| --- | --- |
| `RX QUEUES` share and `rxq skew` | Packets (or bytes, for gVNIC) per queue. Skew is busiest ÷ mean: 1.0 is even, and with N queues the worst is N. |
| `queue:rx-N` drops | Drops counted on one queue. |
| `QUEUE INTERRUPTS` | Interrupts per second for each queue's IRQ, by CPU. Shows which core serves which queue, even when the driver has no per-queue counters. |
| finding *"N% of its queue interrupts went to cpuX"* | All queues are served by one core. |

**If load is uneven:** check how many flows the transfer uses (`iperf3 -P`), the queue count (`ethtool -l`), which header fields RSS hashes (`ethtool -n IFACE rx-flow-hash tcp4`) and IRQ affinity (`/proc/irq/N/smp_affinity_list`). `packetforge inspect` saves all of these. With one queue, Receive Packet Steering (`/sys/class/net/IFACE/queues/rx-0/rps_cpus`) can spread the work after the first core.

## Cores and softirq

Packet processing runs in softirq context (NET_RX) on the core that took the interrupt.

| Shown as | Meaning |
| --- | --- |
| `busy`, `softirq`, `irq` | Share of the core's time, from `/proc/stat`. |
| `NET_RX/s` | Receive softirqs per second on that core. |
| `squeezed` | Times the softirq stopped with packets still waiting, because it used up its budget (`net.core.netdev_budget` packets or `netdev_budget_usecs`). |
| `backlog drops` | Packets dropped because the core's backlog queue was full (`net.core.netdev_max_backlog`). Matters mainly with RPS. |

**A core at ~100% with high softirq while others idle is the classic single-core limit.** The flow, or the only queue, is pinned to that core. More cores don't help until the traffic is spread. A core that is busy *outside* softirq is doing something else: a user-space firewall, a VPN daemon, encryption.

Steady `squeezed` counts mean softirq runs out of budget: raising `netdev_budget` can help, but usually the core is simply saturated.

## Netfilter, routing and sockets: kernel drop reasons

With root, PacketForge counts every `kfree_skb` drop by the kernel's own reason code (Linux 5.17+). Some common ones:

| Reason | Meaning |
| --- | --- |
| `NETFILTER_DROP` | An iptables or nftables rule dropped it, or conntrack refused it (table full, invalid state). |
| `NO_SOCKET` | Nothing listening on the destination port. |
| `SOCKET_RCVBUFF` | The receiving application didn't read fast enough. |
| `IP_INNOROUTES`, `IP_OUTNOROUTES` | No route. |
| `NEIGH_*` | Neighbour (ARP/NDP) problems. |
| `QDISC_DROP`, `QDISC_OVERLIMIT` | The egress queue discipline dropped it, for example a shaper. |
| `TCP_OLD_DATA`, `TCP_OLD_SEQUENCE` | A TCP receiver on this host discarded duplicate data, usually retransmissions. A symptom of loss elsewhere. |
| `CPU_BACKLOG` | Same as backlog drops above. |

The tracepoint is host-wide: it covers every interface and namespace on the box. The full list is in the kernel's `include/net/dropreason-core.h`. PacketForge reads the names from the running kernel, so new reasons show up by name.

**Connection tracking** is shown when conntrack is loaded. A firewall near `nf_conntrack_max` drops new flows as `NETFILTER_DROP`.

## The transfer itself

With iperf3 output, each sample also has the transfer's goodput and the sender's TCP retransmits for that second.

- **Retransmits with no drop counter moving on the box** mean the loss is elsewhere on the path: the sender's host, the cloud network, the receiver.
- **Goodput far below what the box forwards** means the box isn't the limit: look at the endpoints, the window size or the RTT.
- **Throughput falling in some seconds only:** the findings list which counters moved in those seconds.
