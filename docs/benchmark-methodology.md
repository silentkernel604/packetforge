# Interpreting performance

For v1.0 follow the [cloud protocol](validation/cloud-validation.md). For independent hardware claims use the [physical protocol](validation/methodology.md) and [mode controls](../benchmarks/modes.md). PPS counts received frames per second. Mpps divides that value by one million. Frame Gbps includes FCS. Wire Gbps includes another 20 byte-times per frame for preamble, start delimiter and gap. TCP goodput measures delivered payload and can hide retransmissions.

For a **synthetic arithmetic example**, 5,000 received 64-byte frames over five seconds equal 1,000 PPS, 0.001 Mpps, 0.000512 frame Gbps and 0.000672 wire Gbps. Equal sent and received totals mean zero observed packet loss.

Check RSS and worker balance using [queue evidence](../benchmarks/README.md#receive-queue-validation). IRQ and SoftIRQ percentages are fractions of per-core CPU ticks across the host. NUMA placement matters because a remote core may cross memory controllers to access NIC buffers. Keep placement fixed. See [DPDK polling](validation/dpdk-forwarding.md) and [observer cost](validation/monitoring-overhead.md).
