# Troubleshooting

| Symptom | Check |
| --- | --- |
| Cannot load BPF | Run `packetforge doctor --profile monitor`. Check permissions, kernel support, libbpf and matching probe objects. Use stats-only for a nonprivileged check. |
| XDP link already occupied | Inspect `ip -details link show`. Choose an unused dedicated port and leave the existing owner intact. |
| No trace reasons | Check tracefs access and the reason layout in [drop diagnostics](inspect-and-drops.md). |
| Empty dashboard | Check the results directory, run manifest and excluded counts. Open the smoke view explicitly. Rerun legacy trials lacking raw evidence. |
| Missed samples | Increase the interval or reduce monitoring detail. Review collection duration and errors. |
| Inconclusive capacity | Recheck calibration, loss, cable order, offered rates and all queue counters. Preserve failed runs. |
| DPDK telemetry unavailable | Check the file prefix, socket permissions and PMD statistics. Kernel interface counters cannot replace them. |
