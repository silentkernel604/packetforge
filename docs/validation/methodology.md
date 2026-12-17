# Physical validation protocol

**BLOCKED — HARDWARE REQUIRED.** No physical scores have been collected. Use the [lab checklist](hardware-lab.md) and [runner controls](../../benchmarks/modes.md).

1. Capture the generator and DUT inventories. Freeze firmware, link settings, MTU, cabling, clocks, NUMA allocation, packet lengths, profile order, duration and monitoring profile. Log every exception.
2. Connect generator ports directly. Calibrate each rate and direction without the DUT. Save per-port TX/RX, timestamps, losses and generator CPU. Reject an underdriven step. Reconfirm after the session.
3. Insert the DUT and explicitly prepare one [Linux](linux-forwarding.md), [XDP](xdp-forwarding.md) or [DPDK](dpdk-forwarding.md) path. First demonstrate two-way endpoint delivery, even for one-way trials. Record the forwarding mechanism and applicable filtering.
4. Run every workload below on each architecture. Use at least three repeats and identical durations. Use the same fixed offered load for cross-architecture comparisons. Run the bounded search separately. Record failed steps too.
5. Preserve each output directory. Use `python3 scripts/lab-matrix.py results` to review repeats, medians and ranges by workload. Its 45 cells cover the three paths across six fixed sizes, IMIX, single, multiple, bidirectional, three TCP tests, sustained and capacity. It never initiates traffic. A populated cell alone does not establish physical provenance.
6. Inspect raw loss, RX queues, host CPU and RAM, per-core IRQ, NIC errors and [instrumentation cost](monitoring-overhead.md). Report levels and variability. Include missing and inconclusive results. Verify the highest loss-free step from capacity.json against every repeat.
7. Archive originals privately with checksums. Prepare a separate redacted copy without hostnames, cloud placement, addresses, PCI identifiers or lab paths. Review all JSON and JSONL before publication. Record redactions, software revisions and the exact test conditions.
