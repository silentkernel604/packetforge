# Comparing Linux, XDP and DPDK

Run the Python controller on the device under test (DUT). Keep management traffic on a separate link. Use dedicated, isolated lab ports with no route to production. A run measures **one already configured forwarding path**. It leaves driver bindings unchanged. XDP runs temporarily take over ingress on both selected lab interfaces.

```text
TRex port 0 ─── DUT port A ── forwarding path ── DUT port B ─── TRex port 1
                   └──── Python samples local counters ────┘
```

The Linux baseline requires a working two-port bridge. For XDP, remove the bridge and select two dedicated, up, standalone Ethernet ports. The [forwarder](../docs/xdp.md#two-port-forwarding) requires both hooks to be free. Never use management ports. For DPDK run the [two-port forwarder](../docs/dpdk.md) with telemetry enabled and promiscuous reception for peer-addressed frames.

## Profiles

Run `python3 benchmarks/runner.py plan` to see the matrix without sending traffic. Run `make test-benchmarks` for offline checks.

| Tool | Profiles shared across all three paths | Workload |
| --- | --- | --- |
| TRex STL | 64, 128, 256, 512, 1024, 1518 | Fixed Ethernet lengths including four FCS bytes |
| TRex STL | imix | 64, 594 and 1518 bytes at a 7:4:1 packet ratio |
| TRex STL | single, multiple | One or eight distinct IPv4 source and UDP source port pairs at 512 bytes by default |
| TRex STL | bidirectional | One 512-byte flow per direction |
| iperf3 | tcp-single, tcp-multiple, tcp-bidirectional | One, four or simultaneous opposite TCP streams |

See [benchmark modes](modes.md) for sustained-load and capacity measurement, configuration limits and wire-rate calculations.

The single-flow case repeats the fixed 512-byte baseline. See [matrix.json](profiles/matrix.json). TRex uses benchmark addresses in 198.18.0.0/15 and sends to the opposite generator port's MAC. In default functional mode, tagged latency streams offer 120–12,000 packets/s per direction in aggregate. The functional iperf3 limit is 10 Mbit/s per stream. Use functional mode for fixed-load validation.

## Run the frame matrix

Use Python 3.10+ and the Python STL client supplied with the matching TRex server. Set PYTHONPATH to its scripts/automation/trex_control_plane/interactive directory if needed. Reserve idle, empty TRex ports 0 and 1 with latency statistics support. The client acquires without forcing ownership, clears statistics and removes test streams when done.

Build the socket monitor with `make`. Linux and XDP runs use libbpf and need BPF and packet socket privileges. Install iproute2, ethtool and Linux perf for device and CPU measurements. Use `--no-bpf` to explicitly omit socket observations. Run each line **only after preparing the corresponding path**. Replace interface names and the example generator management address.

```sh
python3 benchmarks/runner.py run linux --interfaces lab0 lab1 --trex 192.168.50.10 --output results/linux
python3 benchmarks/runner.py run xdp --forward --interfaces lab0 lab1 --trex 192.168.50.10 --output results/xdp
python3 benchmarks/runner.py run dpdk --socket /var/run/dpdk/rte/dpdk_telemetry.v2 --trex 192.168.50.10 --output results/dpdk
python3 benchmarks/runner.py compare results/linux results/xdp results/dpdk > results/frames.csv
```

The default is three ten-second trials per profile. Use `--profiles 64 imix`, `--repeat 1`, `--seconds 5` or `--pps 1200` to narrow a run. Each output directory must be new. Completed trials survive a later failure. Verify traffic reaches the opposite port before interpreting loss.

### XDP acceptance checks

Run from the built source tree with libbpf 1.x, iproute2 and permission to load BPF, administer the two links and open packet sockets. The required `--forward` flag enables the forwarding attachment. The optional `--no-bpf` flag disables only the extra socket monitor.

Before **each** timed trial, PacketForge runs a separate two-second bidirectional check using the same traffic tool. TRex must report received packets on the opposite port in both directions. The TCP check requires positive receiver bytes for both streams. Both ingress counters must advance under the expected program ID. This check is outside the measurement window.

List the TRex port 0 or iperf3 client side **first** in `--interfaces`. The second interface faces port 1 or the server. Rebuild the XDP object with `make` after upgrading. The forwarder now counts both packets and frame bytes.

- TRex requires positive delivery in every active direction. For each direction, received packets must be at most the redirect count and redirects must be at most the transmitted count. A one-way trial requires zero reverse redirects. The trial totals must match the per-direction evidence.
- TCP requires redirects in both directions, including ACK traffic. Each data direction must carry at least the receiver's reported payload bytes in redirected frames. The counters include headers and retransmissions.
- Both stages require the same positive program ID and two unchanged attachment modes. A failed check prevents publication of that trial. The comparison CLI rejects invalid XDP evidence and the dashboard excludes it from the API and Prometheus.

Use isolated ports. Aggregate counters can detect inconsistent measurements but cannot identify individual flows or prove that every redirect succeeded. Background traffic can invalidate a clean run or mask loss. Verify cabling and routing independently.

## Trial schema

Completed trial JSON uses [schema version 1](trial-v1.schema.json). See the [example XDP trial](../tests/xdp-trial-v1.json). The schema describes each trial file. Capacity summaries and hardware interval streams are separate formats. The writer and both readers also check relationships between fields, including per-direction attribution. Unknown or malformed versions are rejected. Unversioned files are diagnostic only. Readers require raw evidence before scoring standalone v1 files. Rerun historical XDP measurements missing per-direction offers or TCP byte counters.

`flows` counts simultaneous streams **per active direction**. The runner uses the same value for iperf3 parallelism and trial metadata. TCP single and bidirectional use one stream per direction. TCP multiple uses four. Rerun old trials with incorrect stream metadata.

## TCP goodput

For this separate setup, connect two Linux endpoints through the DUT. Install iperf3 3.18 on each. Start the server on its test IP with `iperf3 -s -B 198.18.0.2`. The controller invokes the client via noninteractive SSH using the current user's configuration. Confirm the client's route to the server crosses the DUT. The management IP below is an example.

```sh
python3 benchmarks/runner.py run linux --interfaces lab0 lab1 --client 192.168.50.11 --iperf 198.18.0.2 --output results/tcp-linux
```

Repeat for XDP and DPDK using the corresponding DUT options above. Compare the three new directories with the same compare command. A local smoke test can use `--interfaces lo --iperf 127.0.0.1 --no-bpf` without a client. The comparison command rejects loopback samples.

## Interpreting results

Each trial writes JSON. The CSV groups identical mode, engine, profile, duration, flow count and configured rate, showing sample counts and medians of available values. Keep hardware, core allocation, offloads, monitoring settings and link speeds constant. Missing values are null or blank. Driver-reported zeros may indicate unsupported counters.

| Signal | Scope |
| --- | --- |
| Gbps and Mpps | TRex received frames on the expected opposite port divided by requested duration. Includes FCS, excludes preamble and interframe gap. Both directions sum together. |
| Loss and latency | TRex missing packets as a percentage of sent packets. Latency is the receive-weighted mean of TRex's smoothed stream estimates in microseconds. |
| TCP | Receiver application goodput and available sender mean RTT values in microseconds. TCP retransmissions obscure frame loss. Use TRex for packet metrics. |
| CPU, RAM, interrupts | Per-CPU busy tick percentage, final RAM use from MemAvailable and per-IRQ per-CPU deltas across the host. |
| Linux and XDP | sysfs and ethtool driver counter deltas including recognized queues. Socket eBPF protocol totals are in JSON. Early XDP redirects may bypass those sockets. |
| DPDK | The local v2 socket must expose exactly two ports. The runner reads ethdev stats and extended NIC counters, including queue counters where provided. Linux interface names are unnecessary. |
| Cycles per packet | System-wide perf cycles divided by delivered TRex packets, including polling and background work. Requires access to hardware counters. |
| Gbps per watt | Delivered throughput divided by average CPU package power from readable RAPL package energy counters. Excludes NIC and other system power. Assumes at most one wrap per interval. |

Host measurement windows include control and drain time. Inspect window_s in the raw JSON. Short runs are sensitive to that overhead. Prefer repeated trials on a quiet host.

## Receive queue validation

The TRex `multiple` profile varies the IPv4 source address and UDP source port together. This supplies distinct inputs even when hardware hashes only IP addresses. Eight flows need not occupy four queues evenly. Repeat with more flows when studying scaling.

Each sample records `rss` by port. PacketForge DPDK exports supported, requested and driver-reported effective RSS masks, readback status, queue count and worker count. Unsupported readback leaves the effective field absent. Linux and XDP record sysfs RX queue counts and UDP/IPv4 hash fields when ethtool supports the query.

For `multiple`, inspect `queue_validation` in the raw JSON. It identifies the busiest measured ingress, received counts, percentage shares, active queues and DPDK worker totals. The runner uses per-queue software counts from the forwarder's RX bursts or recognized Linux driver RX packet counters. Hardware totals stay separate to avoid double counting.

Every configured port must supply one RX packet counter per queue, including explicit zeros on idle secondary ports. Missing counters make a trial ineligible. The dashboard and CLI recheck saved counters before using older reports. The comparison policy requires unchanged configuration, at least two queues and every queue active. Each share must fall between half and twice the equal share. For four queues that means 12.5–50% each. The main ingress must account for 90–110% of generated packets and other measured ports together at most 10%. DPDK also requires multiple polling workers. These are screening thresholds. They cannot prove CPU affinity, NIC hash quality or the cause of skew. Substantial packet loss can make the check inconclusive.

Missing evidence, single-queue baselines and failed checks remain in the raw files for diagnosis. The CSV and dashboard omit those multi-flow trials. Capacity search stops with `inconclusive_queues`. Comparisons group by RX queues and separate DPDK configurations with fewer polling workers than queues. Linux queue count is not a measurement of active CPUs. Check interrupts and per-core utilization separately.

## Hardware inventory and drops

Each run saves [hardware discovery](../docs/inspect-and-drops.md) in `metadata/inventory.json`. The trial and capacity summary reference it via `inventory_file`. Compare those inventories before interpreting performance differences. The `drop_analysis` section of each trial and interval keeps device counters and host-wide kernel reasons separate. These counts may overlap. Kernel tracing is optional and is skipped for DPDK and `--no-bpf`.

## Hardware timeline

The default `--monitoring detailed` includes driver counters, trace reasons where available, frequency and CPU temperature. Standard adds IRQ and queue measurements to CPU, RAM and interface totals. Use `--monitoring minimal` for the smallest polling workload. Mandatory queue and XDP validation still run at the boundaries. Sampling defaults to one second. Select `--sample-interval 0.25` through `--sample-interval 10` in seconds. Each JSONL row records actual window and collection times, resets, optional collector errors, rates and available per-core tick fractions. Queue imbalance is the largest observed RX rate divided by the mean for that device. Check completeness first. Hardware summary offsets bracket the traffic call. Review [monitoring overhead](../docs/validation/monitoring-overhead.md). Linux and XDP use interface statistics and available ethtool counters. DPDK reads both ports through telemetry, including driver statistics and available PacketForge polling counters. Sampling adds some host CPU and disk activity. Use the same monitoring setup for each architecture.

For a trial named `tcp-single-1.json`, the runner writes the following files in the output directory.

| File | Contents |
| --- | --- |
| `tcp-single-1.jsonl` | One JSON object per interval, flushed during traffic. Each includes a run ID, architecture, profile, loopback flag, Unix timestamp, elapsed seconds, actual window length, per-core busy percentages, RAM use, NIC and queue deltas, and per-IRQ per-core deltas where available. |
| `hardware.live` | Latest periodic sample, replaced atomically for the [dashboard](../dashboard/README.md). Removed on normal completion or interruption. |
| `tcp-single-1.json` | Completed trial with full-window metrics and a `hardware` summary containing the timeline filename, interval count, missed samples, peak RAM, per-core peak CPU and the last sampling error if one occurred. |

Inspect the intervals with jq, replacing the path with your run directory.

```sh
jq -c '{elapsed_s, window_s, cpu_pct, ram_pct_end, queues, interrupts}' results/smoke/tcp-single-1.jsonl
```

The last interval can be shorter than one second. Windows shorter than half the requested interval still contribute counters but are excluded from CPU peaks because a few ticks can distort the percentage. RAM peaks include the initial reading. A failed poll or skipped deadline increases `missed`. The next sample spans the gap. Use `window_s` when calculating rates. An interrupted run can leave partial JSONL for diagnosis. Only completed JSON trials enter comparisons.

These observations cover the traffic call, including generator startup and teardown. CPU percentages are interval averages and RAM is sampled at an instant. Brief spikes can be missed. Queue packet counts show activity. Check driver-specific drop, missed-packet or ring-full counters for evidence of congestion within an interval. Exact saturation timing requires finer instrumentation.

## Cloud VM paths

Use the [cloud procedure](../docs/validation/cloud-validation.md) for bounded private iperf3 TCP and UDP. The [required matrix](../docs/validation/cloud-benchmark-matrix.md) covers a client baseline and Linux routing through a separate DUT. Keep physical TRex modes on the dedicated lab. See [environment metadata](../docs/results-schema.md).
