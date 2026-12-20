# PacketForge

Run a transfer through a Linux box and see, second by second, where its throughput is lost: which core, which queue, which drop counter.

[![CI](https://github.com/silentkernel604/packetforge/actions/workflows/ci.yml/badge.svg)](https://github.com/silentkernel604/packetforge/actions/workflows/ci.yml)

## Why

I put a Linux-based virtual firewall in front of a test VM on Google Cloud. Ping worked, but large file transfers through it crawled, and neither I nor the vendor could say why. I wanted to see what the firewall was doing *at the moment* throughput stalled. Was one core saturated? Was all traffic landing on one receive queue? Which counter was dropping packets? [The full story](docs/case-study-gcp-firewall.md).

PacketForge answers those questions on any Linux box in the path that you can log in to: a router, a firewall VM, a load balancer or an end host.

## What it looks at

A received packet passes these stages. Each one has a counter that moves when it can't keep up:

```text
NIC / cloud vNIC ──► RX queue ──► IRQ on a core ──► softirq (NET_RX) ──► backlog ──► netfilter, routing, socket
  rx_missed_errors    per-queue     /proc/interrupts   /proc/stat softirq     softnet_stat   skb:kfree_skb
  cloud shaping       packets,      by CPU             time_squeeze           drops          drop reasons
  (ENA allowance)     bytes, drops                                                            (NETFILTER_DROP, ...)
```

Every second PacketForge records, for each interface you name:

- **Throughput:** RX and TX bits and packets per second.
- **Queues:** packets or bytes per RX queue and how uneven they are (busiest queue ÷ mean), plus queue interrupts by CPU.
- **Cores:** busy %, softirq %, NET_RX softirqs per second, softirq budget exhaustion (`time_squeeze`) and backlog drops, per CPU.
- **Drops:** interface and driver drop counters (including cloud shaping counters such as ENA's `bw_in_allowance_exceeded`), per-queue drops, and the kernel's own drop reasons from the `skb:kfree_skb` tracepoint.
- **Connection tracking:** entries in use against the limit.

When the transfer is iperf3, its per-second goodput and TCP retransmits are lined up with those samples. At the end, PacketForge says where throughput went. [What each counter means and what to check next](docs/reading-the-output.md).

## Quick start

On the Linux box in the path (Ubuntu 24.04, Debian 12 or later; Python 3.10+):

```sh
sudo apt install clang libbpf-dev ethtool iperf3
git clone https://github.com/silentkernel604/packetforge.git
cd packetforge
make
sudo make install          # optional: installs /usr/local/bin/packetforge
packetforge doctor         # what this machine lets PacketForge see
```

Watch live while traffic flows:

```sh
sudo packetforge watch -i eth0 -i eth1
```

Or run the transfer and record it. Put iperf3's server on one side of the box and run the client on the other, here over SSH:

```sh
sudo packetforge run -i eth0 -i eth1 -- \
  ssh client iperf3 -c 10.0.2.10 -P 4 -t 30 --json-stream
```

Use `--json-stream` on iperf3 3.17 and later, or `-J` on older versions. Any other command works too; you then get the box's counters without goodput or retransmits. Each run is saved as JSON (`packetforge-DATE.json`, or `-o FILE`), and `packetforge report FILE` shows it again.

Without root, everything except the kernel drop reasons still works.

## Example

A 5-second TCP transfer through a router namespace whose firewall drops 0.1% of forwarded packets (from `make smoke`):

```text
     t  transfer   retr │         r0 rx/tx Mbps          r1 rx/tx Mbps │ busiest cpu  busy softirq │ rxq skew │ drops
   1.0   17,496  16636 │     17,682/18                  18/17,671     │ cpu0       44%     22%    │          │ kernel TCP_OLD_SEQUENCE=212, kernel TCP_OLD_DATA=144 +1
   2.0   17,535  11617 │     17,681/18                  18/17,678     │ cpu1       43%     20%    │          │ kernel TCP_OLD_SEQUENCE=166, kernel NETFILTER_DROP=89 +2
   ...

WHERE THROUGHPUT WENT
  Median transfer goodput: 17,535 Mbps over 5 samples.
  Drops, by counter (counters can overlap; don't add them up):
    kernel TCP_OLD_SEQUENCE                               896  in 5 samples
    kernel TCP_OLD_DATA                                   494  in 5 samples
    kernel NETFILTER_DROP                                 423  in 5 samples
  TCP retransmitted 66,354 segments; the sender saw loss or reordering on the path.
```

The firewall's drops show as `NETFILTER_DROP`. Here client, router and server share one kernel, so the receiver's `TCP_OLD_*` drops of duplicate retransmitted data appear too. On a real router you see only the router's own drops.

## Commands

| Command | What it does |
| --- | --- |
| `packetforge watch -i IFACE ...` | Live view, refreshed each second. `--json` prints one sample per line instead. |
| `packetforge run -i IFACE ... -- COMMAND` | Runs the command, samples every second while it runs, lines up iperf3 results, prints findings, saves the run. |
| `packetforge report FILE` | Shows a saved run again. |
| `packetforge inspect` | The box as JSON: CPUs, NUMA, NIC drivers, queues, rings, RSS, IRQ affinity, RPS and network sysctls. Saved with every run. |
| `packetforge doctor` | Checks tools, permissions and which per-queue counters each NIC's driver provides. |

## Limits

- **1-second resolution** by default (`--interval` down to 0.2 s). CPU percentages come from scheduler ticks, typically 100 per second per core.
- **Kernel drop reasons are host-wide** and need root, Linux 5.17 or later, and tracefs. `NOT_SPECIFIED` can include packets freed for reasons that are not losses.
- **Per-queue counters depend on the driver.** gVNIC counts bytes, not packets, per queue; recent virtio_net only counts drops. Where queue counters are missing, the queue interrupts per CPU show how load is spread.
- **Counters overlap.** One lost packet can move several of them. Read them as places to look, not as a sum.
- **Only boxes you can log in to.** A managed appliance needs its vendor's counters; PacketForge on a client only describes the client.

## Development

```sh
make test     # unit tests from fixtures, no root
sudo make smoke   # end to end: a transfer through a namespace router with firewall drops
```

The code is one Python package with no dependencies beyond the standard library, plus a 30-line BPF program for the drop reasons:

```text
packetforge/counters.py   read /proc, /sys and ethtool
packetforge/drops.py      kernel drop reasons (bpf/drop_reasons.bpf.c, loaded with libbpf)
packetforge/interval.py   two snapshots → one per-second sample
packetforge/iperf.py      iperf3 JSON → per-second goodput, aligned with the samples
packetforge/report.py     terminal views and findings
packetforge/inventory.py  packetforge inspect
packetforge/cli.py        commands
```

GPL-2.0-or-later. See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md).
