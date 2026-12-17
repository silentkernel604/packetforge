# PacketForge 0.9.0-beta.1 preparation

Unreleased. This beta targets Linux lab evaluation.

- Require cloud VM performance and functional evidence for v1.0. Defer independent physical capacity qualification to PF-012B.
- Add direct and routed private iperf3 profiles with aggregate budgets, UDP loss, guest route and delivery checks, environment-aware dashboard exports and schema-1 compatibility.
- Add GCP reference infrastructure and isolated hosted integration checks. Update GitHub Actions runtimes. External Grafana remains unverified.

- Cross-check TRex frame and wire throughput, loss, packet rate, directional XDP evidence and complete RSS counters. Verify iperf3 goodput against actual receiver intervals.
- Separate smoke results, completed trials and interrupted runs. Preserve atomic manifests, inventories, configuration fingerprints and hardware timelines.
- Add diagnostics, version reporting, monitoring profiles, per-core interrupt rates and dashboard history.
- Add installation checks, privileged lab checks and draft-only release automation.

Historical results missing measurement evidence require a rerun for verified comparison. Physical 10 GbE validation remains open. Rebuild all probes and use a fresh installation prefix when upgrading from an unmanaged development install.
