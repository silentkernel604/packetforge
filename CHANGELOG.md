# Changelog

## 0.1.0

PacketForge restarted around one purpose: run a transfer through a Linux box and see, second by second, where its throughput is lost.

- `watch` and `run`: per-second interface, queue, core and drop counters, kernel drop reasons, and iperf3 goodput and retransmits lined up with them; findings at the end of a run.
- `inspect`, `doctor` and `report`.
- Removed: the DPDK and XDP forwarders, the XDP lab firewall, the TRex benchmark matrix, the dashboard and Grafana setup, Terraform templates, release automation and the validation documents. They are in the history before this version.
