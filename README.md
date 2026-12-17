# PacketForge

PacketForge is a Linux network performance lab for comparing kernel, XDP and DPDK packet forwarding. Run throughput tests with iperf3 or TRex and watch per-core CPU usage, memory, NIC counters and interrupts as traffic flows.

[![CI](https://github.com/silentkernel604/packetforge/actions/workflows/ci.yml/badge.svg)](https://github.com/silentkernel604/packetforge/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/silentkernel604/packetforge?include_prereleases)](https://github.com/silentkernel604/packetforge/releases)

**Beta preparation.** v1.0 requires [cloud VM validation](docs/validation/cloud-validation.md) and the [supported benchmark matrix](docs/validation/cloud-benchmark-matrix.md). Actual VM results are pending. See [release readiness](docs/release-readiness-v1.0.0.md).

Use the [three-VM GCP reference lab](docs/validation/gcp-reference-lab.md) and [optional Terraform templates](deploy/gcp/README.md) for private direct and routed tests. Cloud results describe Linux guest-visible performance at an explicit target. Configured limits and vNIC link speeds cannot establish physical capacity. Physical 10 GbE qualification is deferred to PF-012B.

[Quick start](#quick-start) · [Benchmark guide](benchmarks/README.md) · [Dashboard](dashboard/README.md) · [Architecture](docs/architecture.md)

[![PacketForge dashboard with simulated data](dashboard/preview.png)](dashboard/README.md)

## The Story Behind PacketForge

I deployed a Linux-based virtual firewall on Google Cloud. From a test VM behind it, I could ping hosts on the internet without trouble. Then I tried moving a large file. Both uploads and downloads were painfully slow.

The firewall appeared to be the bottleneck. The vendor and I couldn't explain the slowdown at first. I wanted to see what happened **on the firewall at the moment throughput stalled**. Was one CPU core saturated? Were packets piling up on one receive queue? Where could I see drops?

I built PacketForge to investigate those questions in a Linux lab and learn how eBPF, XDP and DPDK handle traffic. [Read the GCP case study and the tests I would run](docs/case-studies/gcp-virtual-firewall-throughput.md).

## Key features


Run `packetforge inspect` to see CPU, memory, NUMA, NIC, IRQ, virtualization and cloud details. Each benchmark saves an inventory automatically. Use `packetforge drops -i eth0` to see device counters alongside host-wide backlog and kernel drop reasons. [Read the measurement guide](docs/inspect-and-drops.md).

Choose `packetforge xdp` for ingress analysis or `packetforge monitor` for bidirectional traffic on one Linux interface. In monitor mode, a socket filter counts traffic in per-CPU eBPF maps. Python reads per-CPU counters each refresh. Packet payloads stay in the kernel.

The [two-port XDP forwarder](docs/xdp.md#two-port-forwarding) runs only during explicitly enabled XDP benchmarks. The analyzer remains pass-through.

Open the [React dashboard and Grafana setup guide](dashboard/README.md) to explore benchmark results. Build with `make dashboard`.

Compare prepared Linux, XDP and DPDK paths with the [benchmark runner](benchmarks/README.md). Choose [functional, sustained or capacity mode](benchmarks/modes.md). Preview the matrix with `python3 benchmarks/runner.py plan`.

Build the [two-port C forwarder](docs/dpdk.md) separately with `make dpdk`. Run `make test-dpdk` to verify both directions using virtual ports.

For isolated lab filtering, see the [Go and XDP firewall](cmd/packetforge/firewall/README.md). It builds separately and supports live policy reloads.

Read the guides [What is eBPF?](docs/ebpf.md) and [What is XDP?](docs/xdp.md) for plain-English explanations, diagrams and technical walkthroughs.

## Architecture

Linux socket probes and kernel tracepoints observe traffic. XDP programs run on ingress. DPDK polls its own devices. The Python runner records trial evidence and the Go server validates saved results for React and Prometheus. See [architecture](docs/architecture.md), [Linux networking](docs/linux-networking.md) and [DPDK](docs/dpdk.md).

## Quick start

On Debian 13 or Ubuntu 24.04 with a BPF-enabled kernel, Python 3.10+ and libbpf 1.x:

```sh
sudo apt install build-essential clang libbpf-dev linux-libc-dev python3 ethtool pciutils
git clone https://github.com/silentkernel604/packetforge.git
cd packetforge
make
make test
sudo make install
packetforge inspect --output inventory.json
sudo packetforge drops --interface eth0 --once
sudo packetforge monitor --interface eth0
```

Use `ip link` to find your interface. Press Ctrl+C to exit. Closing the socket releases the filter and map automatically. No persistent network settings change.

```sh
# One two-second sample
sudo packetforge monitor -i eth0 --interval 2 --once

# Unprivileged interface and host metrics
packetforge monitor -i eth0 --stats-only

# Optional privileged end-to-end test from the built source directory
sudo python3 scripts/smoke.py
```

Full monitoring requires permission to load BPF programs and open a raw packet socket. Containers may deny these even as root. Use a permitted Linux host or select stats-only mode. If clang lacks a BPF target, run `make CLANG=/usr/bin/clang`.

## Installation and CLI

See [installation](docs/installation.md) for Ubuntu 24.04, Debian 13, the Linux amd64 CLI archive and removal instructions. Try the [CLI walkthrough](docs/quickstart.md).

```sh
packetforge version
packetforge doctor
packetforge inspect
```

## Benchmarking and example results

Read the [measurement methodology](docs/benchmark-methodology.md), [result contract](docs/results-schema.md) and [physical validation plan](docs/validation/methodology.md). A synthetic example with 5,000 delivered 64-byte frames in five seconds gives 1,000 PPS and 0.000512 frame Gbps. This is a calculation check only.

## Hardware monitoring

The default window is one second. Rates use actual monotonic elapsed time. Counts and shares cover the last interval.

| Metric | Meaning |
| --- | --- |
| RX and TX | Linux interface bytes and packets per second from sysfs. Bit rates use decimal units. |
| Link use | Each direction's bit rate divided by the reported link speed. Virtual interfaces may report unknown speed. |
| Drops | Changes in kernel rx_dropped and tx_dropped counters. Excludes losses outside those counters, including some hardware and stack drops. |
| SoftIRQ host | Fraction of aggregate CPU ticks spent servicing all software interrupts, from /proc/stat. Includes non-network work. |
| Protocol | Combined RX and TX observations for TCP, UDP, ICMP including ICMPv6, and other traffic. |
| Packet size | Kernel packet lengths in bytes including the visible link header. Six inclusive ranges. |
| CPU | Packet count and percentage of observations handled by each CPU. Idle CPUs are summarized. |

The filter attaches to a dedicated AF_PACKET socket on Ethernet or loopback and returns zero to discard only the monitor's copy. It reads Ethernet, up to two VLAN tags and the IPv4 protocol or IPv6 base next-header field. IPv6 extension chains and unrecognized protocols count as Other. It does not enable promiscuous mode.

Offloads, aggregation, loopback copies and capture location can cause eBPF observations to differ from interface totals or physical wire counts. Per-CPU reads are approximate while traffic is active. Interface counter decreases are treated as resets.

## Testing

`make test` builds the BPF object, exercises the same C classifier with simulated kernel helpers and checks the dashboard calculations without privileges. The optional smoke test loads the real probe and sends a four-byte UDP datagram to a local loopback socket.

## XDP receive analyzer

Rebuild and reinstall after upgrading so both probe objects are available.

```sh
make && sudo make install
sudo packetforge xdp --interface eth0
sudo packetforge xdp -i eth0 --interval 2 --once
```

Each invocation attaches to one interface. Run separate instances for different interfaces. Each refresh shows received packets, bytes, packets/s, bytes/s, bit rate and estimated link use. The four histograms show interval counts and shares across CPUs.

```text
Native XDP
NIC → driver → PacketForge → XDP_PASS → skb → Linux network stack
                    ↓
              per-CPU counters → terminal
```

The kernel selects the default XDP mode. Drivers with native XDP can run before skb allocation. Generic XDP runs later. Check the active mode with `ip -details link show dev eth0` while monitoring. The program always passes frames, including malformed ones. It never forwards, drops or changes packets.

Requires kernel XDP BPF link support and permission to load BPF and administer the interface. The link does not replace an existing XDP program. Exiting releases the link. If the interface is busy or unsupported, use the socket monitor instead.

- Ethernet parsing follows up to two visible 802.1Q or 802.1ad headers. VLAN counts group frames by complete tag depth. Hardware stripping can hide tags.
- IPv4 and IPv6 counts require a complete base header. Protocol counts use the IPv4 protocol or IPv6 base next-header field. Extension chains, non-IP frames and unrecognized protocols appear under Other in the protocol chart.
- Size bins use bytes visible at the XDP hook. Physical wire overhead is excluded. The link percentage is unavailable if the driver reports no speed.

`make test` includes synthetic untagged, VLAN, stacked VLAN, short-frame and rate tests. On a disposable Linux test host with loopback XDP support, run `sudo python3 scripts/smoke.py --xdp` after building to verify both probes and UDP delivery.


## Supported environments and documentation

See [hardware support](docs/hardware-support.md), [limitations](docs/limitations.md), [troubleshooting](docs/troubleshooting.md), [changelog](CHANGELOG.md), [roadmap](ROADMAP.md) and [release process](docs/release-process.md).

## Contributing and security

Follow the [contributing guide](CONTRIBUTING.md) and [security policy](SECURITY.md). Use isolated lab interfaces and review inventory before sharing results.

## License

PacketForge’s original code and documentation are licensed under the [GNU General Public License, version 2](LICENSE) or, at your option, any later version (SPDX `GPL-2.0-or-later`). Third-party components retain their respective licenses.
