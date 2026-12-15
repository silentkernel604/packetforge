# PacketForge

A lightweight Linux terminal monitor for one network interface. A socket filter counts traffic in per-CPU eBPF maps. Python reads one map entry per refresh. Packet payloads stay in the kernel.

## Quick start

On Debian 13 or Ubuntu 24.04 with a BPF-enabled kernel, Python 3.10+ and libbpf 1.x:

```sh
sudo apt install build-essential clang libbpf-dev linux-libc-dev python3
git clone https://github.com/silentkernel604/packetforge.git
cd packetforge
make
make test
sudo make install
sudo packetforge monitor --interface eth0
```

Use `ip link` to find your interface. Press Ctrl+C to exit. Closing the socket releases the filter and map automatically. No persistent network settings change.

```sh
# One two-second sample
sudo packetforge monitor -i eth0 --interval 2 --once

# Unprivileged interface and host metrics
packetforge monitor -i eth0 --stats-only

# Optional privileged end-to-end test from the built source directory
sudo python3 smoke.py
```

Full monitoring requires permission to load BPF programs and open a raw packet socket. Containers may deny these even as root. Use a permitted Linux host or select stats-only mode. If clang lacks a BPF target, run `make CLANG=/usr/bin/clang`.

## Reading the display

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
