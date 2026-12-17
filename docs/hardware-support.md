# Hardware support

Linux guest and bare-metal discovery depends on sysfs, procfs and readable driver data. See [inventory fields](inspect-and-drops.md). Use lab interfaces that support the intended XDP mode and redirect, or a DPDK PMD compatible with the chosen NIC and queue topology. Physical NIC models remain unqualified. Cloud guests can hide speed, interrupts, firmware and package power. Do not infer hardware from missing values.
