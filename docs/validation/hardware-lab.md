# PF-012B · Isolated physical lab checklist

Deferred beyond v1.0. This protocol remains mandatory for physical capacity claims. The [cloud gate](cloud-validation.md) is independent. Use the existing 10 GbE lab manifest for sustained or capacity runs and declare `--environment physical` for physical functional trials. The physical matrix reviewer excludes unidentified and virtual records. Retain original historical evidence separately.

```text
Generator port 0 ── 10 GbE ── DUT port A
Generator port 1 ── 10 GbE ── DUT port B
Separate management network ── both hosts
```

Use dedicated ports and an independent console. Confirm carrier, speed, full duplex, driver, firmware, PCI address, MTU, queues and NUMA locality with `packetforge inspect` and ethtool at both ends. Check that no management interface, production route or switch loop is involved. Keep generator management off test links. Use distinct client and server hosts or isolated endpoints for routed TCP. Record CPU affinity and power settings.

Start with [functional validation](../../benchmarks/README.md). For higher loads, prepare a private copy of the example lab manifest and document the approved ceiling. Never raise a limit to compensate for an underpowered generator. Stop on management path changes or unexpected traffic. Restore only the operator-owned lab configuration and compare link, policy and driver state against the baseline.
