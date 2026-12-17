# PF-012D · Cloud benchmark matrix

**Pending authorized VM access.** No cloud performance scores are recorded. Use the [procedure](cloud-validation.md) and keep a separate evidence directory per test. Record project alias, guest roles, revision, date, approved target, monitoring settings, result paths, failures and operator review. Run at least three comparable trials per path and report median and range. Inspect every repeat before aggregating. Do not count synthetic, cancelled, incomplete or unsupported runs as passes.

| Scenario | Required evidence | Current VM status |
|---|---|---|
| Direct baseline | Matched direct path and client counters without DUT | Pending |
| Routed Linux | Both route lookups, disabled-forwarding control, two-port deltas and endpoint proof | Pending |
| TCP single | One stream, application bytes and actual receiver interval | Pending |
| TCP multiple | Four streams within aggregate budget | Pending |
| TCP bidirectional | Both receiver intervals and payload directions | Pending |
| UDP | udp-single receiver bytes, duration and sender datagrams | Pending |
| Packet loss | Recompute 100 × (sent − received) / sent for 1200-byte UDP datagrams | Pending |
| CPU and memory | Per-core and RAM timelines, elapsed times and sample errors | Pending |
| Virtual NICs | Driver, queue counts, per-interface deltas and inventory on each VM | Pending |
| Kernel drops | Detailed trace and scoped reasons, plus isolated controlled drop test | Pending |
| Monitoring overhead | [Paired repetitions](cloud-monitoring-overhead.md) | Pending |
| Cancellation | Interrupt a running trial with Ctrl+C, inspect cancelled manifest, process exit, endpoint cleanup and exclusion from scores | Pending |
| Generic XDP | Conditional on compatible L2 redirect, actual attachment mode and delivery both ways | Unverified |
| Native XDP | Conditional on native vNIC and redirect support, verify mode and delivery | Unverified |
| DPDK virtual forwarding | Conditional on supported PMD and isolated device ownership, verify both paths and telemetry | Unverified |
| DPDK PCAP | `make test-dpdk` with one and two queues | Passed in CI, virtual PCAP only |

For the drop control run `sudo unshare --net sh -ec 'ip link set lo up; make test-drops'` in an approved guest after building probes. Tracepoint observations have guest-wide scope. Keep controls outside throughput windows. Do not treat an unavailable trace as zero.

For each conditional row, record the platform, driver, capability evidence and exact reason for exclusion or provide verified results. A skipped test or unexplained failure stays open. Use [limitations](cloud-limitations.md) to interpret unsupported modes. Preserve XDP pair and DPDK PCAP regressions regardless of hardware support.

A reviewer must reconcile the guest inventories, private route proof, comparable loads and performance variability. Cancelled tests must have no accepted score. Archive private originals and hashes. Remove identifiers, IPs, hostnames and credentials from public summaries. Redacted copies may no longer satisfy raw validation.
