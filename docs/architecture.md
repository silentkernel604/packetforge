# PacketForge architecture

The [XDP benchmark path](xdp.md#two-port-forwarding) uses a separate redirect program, loaded by the Python benchmark runner on two dedicated interfaces.

The [DPDK forwarder](dpdk.md) runs independently in user space and requires two DPDK ports. Its build and tests are optional.

[Repository overview](../README.md) · [Linux networking](linux-networking.md)

| Command | Kernel program | Controller |
| --- | --- | --- |
| packetforge inspect | None | [Local discovery](../cmd/packetforge/pf_inventory.py) |
| packetforge drops | [skb drop reasons](../ebpf/drop_monitor.bpf.c) | [Drop analysis](../cmd/packetforge/pf_drops.py) |
| packetforge monitor | [Socket filter](../ebpf/packet_monitor.bpf.c) | [Python CLI](../cmd/packetforge/packetforge.py) |
| packetforge xdp | [Receive counter](../xdp/packet_counter.bpf.c) | Python CLI |
| packetforge-fw | [Lab firewall](../xdp/firewall.bpf.c) | [Go controller](../cmd/packetforge/firewall/main.go) |

The monitoring commands load separate objects through libbpf. Each program stores per-CPU counts in a map. Python reads snapshots and calculates changes over elapsed time. The socket monitor also reads device and host counters. Its stats-only option skips BPF loading.

The Go controller embeds the compiled firewall, validates a rules file and publishes a lookup table. Each incoming frame receives a pass or drop decision. The firewall and analyzer each require the XDP attachment on their chosen interface. Run them on separate interfaces or at different times.

Run `make test` for the monitors and `make test-firewall` for the [firewall](../cmd/packetforge/firewall/README.md). These targets work without attaching programs. The [smoke test](../scripts/smoke.py) requires kernel privileges.
