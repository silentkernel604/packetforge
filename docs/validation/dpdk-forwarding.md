# DPDK validation

Follow the [forwarder guide](../dpdk.md). Verify port identity, memory locality, queue ownership and dedicated worker placement before starting. Record PMD, hugepages, polling cores, burst size, RSS inputs, link state and telemetry socket. Inspect queue deltas for both ports. A polling core can be busy without forwarding packets. Use generator delivery and PMD statistics to measure loss. Never bind a management device. The PCAP test verifies software behavior only.
