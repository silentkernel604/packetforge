# Known limitations

Physical 10 GbE forwarding, generator limits, multi-queue scaling, CPU locality and observer cost remain unverified. Device counters can overlap with kernel drop evidence. Aggregate XDP counters cannot identify every packet. Virtual PCAP and loopback do not establish physical capacity. Collection intervals may hide transient events. Software, hardware and privilege differences can leave optional fields unavailable. Run the dashboard on a trusted single-user lab machine. Release evidence and remaining checks are tracked in the repository readiness document.
