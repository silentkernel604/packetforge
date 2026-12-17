# Hardware discovery and packet drop analysis

Use these commands on the machine under test. The inventory describes the system visible to the runner. In a VM, that means the guest view.

```sh
packetforge inspect
packetforge inspect --output inventory.json
sudo packetforge drops --interface eth0 --interval 2 --once
packetforge drops --interface eth0 --stats-only --once
```

## Compare the machines first

The first command prints JSON. The second writes the same format to a file. The [benchmark runner](../benchmarks/README.md) takes one inventory before measured traffic and saves it as `metadata/inventory.json` within each new output directory. Each trial and capacity summary includes its relative `inventory_file` path. Keep that directory with the measurements. Runtime counters and per-trial RSS checks remain in the trial files.

| Field | Source and interpretation |
| --- | --- |
| `cpu` | Linux CPU model, architecture, logical thread count, distinct thread sibling groups and per-thread frequency in MHz and governor. Frequency is an observation at discovery time. |
| `ram_bytes`, `numa` | Linux MemTotal in bytes, node CPU lists, reported memory and distance matrix. Container memory limits can be lower. |
| `interfaces` | Linux network devices with driver and firmware versions, model and PCI IDs, carrier, reported speed in Mbit/s, duplex, queue counts and NUMA node. Check carrier before interpreting speed. |
| `rss`, `offloads`, `irq_affinity` under each device | RSS indirection and hash functions, IPv4/IPv6 TCP and UDP hash inputs, ethtool features and configured/effective IRQ CPU lists. MSI vectors can include control interrupts. |
| `pci_network`, `dpdk` | PCI network devices including those bound to VFIO. DPDK runs also save available port info, link status and PacketForge RSS telemetry. |
| `kernel`, `virtualization`, `platform`, `cloud` | Kernel release, VM and container hints, DMI vendor/product fields, and locally available cloud provider, instance type, region and zone. |

Install `ethtool` and `pciutils` for driver and PCI details. Unavailable fields generally appear as `null`. A missing governor or firmware version is common in guests. Discovery reads local Linux files and utilities. It makes no cloud metadata requests. It selects specific cloud-init fields and omits RSS hash keys. Review inventory before publishing it because it can reveal hardware, interface names and deployment location.

## Follow a loss through the stack

```text
NIC receive counters → RX queues → kernel backlog → Netfilter → socket
        │                  │               │            │          │
        └── driver stats ──┘          softnet_stat      └── skb:kfree_skb
```

The terminal monitor includes the drop panel. The standalone `drops` command requires no packet socket. A benchmark saves `drop_analysis` in each completed trial and each JSONL interval. The dashboard shows the selected trial's counters. **Never add these rows together.** A packet can affect multiple counters. Host activity on unrelated interfaces can also change the results.

| Observation | Scope | What it measures |
| --- | --- | --- |
| NIC missed packets | Device | Linux `rx_missed_errors` or DPDK `imissed`. Driver coverage varies, especially on virtual devices. |
| RX queue drops | Device and queue | Recognized RX queue drop or discard counters from ethtool or DPDK xstats. Each key stays separate. |
| Kernel backlog | Host | Change in the second hexadecimal column of `/proc/net/softnet_stat` across CPUs. |
| Firewall | Host | `NETFILTER_DROP` events. They do not identify a rule or include native XDP firewall decisions. |
| Socket receive buffer | Host | `SOCKET_RCVBUFF` events. Other socket reasons retain their names. |
| Unknown | Host | Unspecified, unmapped and out-of-range reasons. Named reasons such as `NO_SOCKET` remain separate. |

For example, rising queue discards alongside a quiet socket row suggest inspecting queue balance and IRQ affinity first. Rising `SOCKET_RCVBUFF` events suggest investigating receive buffer pressure and application read rates. Confirm the affected traffic in an isolated run. An skb free event alone cannot establish end-to-end packet loss.

## Tracepoint support and checks

The [eBPF probe](../ebpf/drop_monitor.bpf.c) counts events per CPU without copying packet data. PacketForge reads the running kernel's `events/skb/kfree_skb/format` under tracefs, selects a four-byte reason field at a supported offset (20, 24, 28 or 36 bytes) and decodes the kernel's own numeric reason names. It tracks codes 0–255 and a shared overflow bucket. It closes its tracepoint link at exit.

Use a Linux host with readable tracefs, a reason-bearing tracepoint and permissions for BPF and tracing. Missing support, permissions or symbols leave trace data unavailable with a diagnostic. Use `--stats-only` for unprivileged device and backlog data. Benchmark `--no-bpf` and DPDK runs skip kernel tracing. DPDK polls the NIC directly, so kernel skb observations cannot measure its forwarding losses. A reported zero means the selected counter did not advance. An unavailable counter appears as `n/a`, a dash or JSON null.

Run `make test` for unprivileged checks. On a supported lab host with loopback up, `sudo make test-drops` verifies events on a closed local UDP port and a small receive buffer. It uses no external destination and changes no firewall rules.
