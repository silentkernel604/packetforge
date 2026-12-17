# PacketForge 0.9.0-beta.1 preparation

Unreleased. This beta targets Linux lab evaluation.

- Cross-check TRex frame and wire throughput, loss, packet rate, directional XDP evidence and complete RSS counters. Verify iperf3 goodput against actual receiver intervals.
- Separate smoke results, completed trials and interrupted runs. Preserve atomic manifests, inventories, configuration fingerprints and hardware timelines.
- Add diagnostics, version reporting, monitoring profiles, per-core interrupt rates and dashboard history.
- Add installation checks, privileged lab checks and draft-only release automation.

Historical results missing measurement evidence require a rerun for verified comparison. Physical 10 GbE validation remains open. Rebuild all probes and use a fresh installation prefix when upgrading from an unmanaged development install.
