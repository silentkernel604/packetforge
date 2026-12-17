# PacketForge v1.0.0 release readiness

**READY FOR BETA · 0.9.0-beta.1**. Mandatory three-VM functional and performance acceptance remains open. Physical validation is deferred beyond v1.0. The original verification history follows the revised gate table. No tag, draft or release has been published by this work.

## Revised release gates

| Task | State | Evidence and next check |
|---|---|---|
| PF-012A · Mandatory cloud VM validation | IMPLEMENTED · VM evidence pending | 8c6f678, d848799. [Cloud runner](../benchmarks/cloud.py), [schema](../benchmarks/trial-v1.schema.json), inventories and dashboard. [42 shared cases](../tests/fixtures/trials/manifest.json), Python and Go validation, browser CSV and namespace tests passed. Run the [procedure](validation/cloud-validation.md) on approved guests. |
| PF-012B · Physical validation | DEFERRED | Existing lab controls and [protocol](validation/hardware-lab.md) retained. No physical claims authorized by cloud results. |
| PF-012C · Mandatory GCP reference | VERIFIED · static scope | 2d2c64f. [Reference lab](validation/gcp-reference-lab.md), [routes](validation/gcp-networking.md) and [templates](../deploy/gcp/README.md). Terraform 1.11.4 fmt -check, init -backend=false and validate passed using google 6.50.0. No deployment. |
| PF-012D · Mandatory supported matrix | BLOCKED · authorized cloud lab required | 3ada138. [Matrix](validation/cloud-benchmark-matrix.md), [overhead](validation/cloud-monitoring-overhead.md) and [limitations](validation/cloud-limitations.md). Virtual PCAP passed. No three-VM scores or confirmed cloud architecture support. Record evidence for each conditional exclusion. |
| PF-012E · Mandatory release documentation | IMPLEMENTED | c66aeda and this revision. Release policy, installation, limits, roadmap and changelog updated. [Hosted CI](https://github.com/silentkernel604/packetforge/actions/runs/50121829319) passed including packaging and offline draft checks. Live draft requires separate authorization. External Grafana unverified. |

The [first protected run](https://github.com/silentkernel604/packetforge/actions/runs/49998737428) and [expanded protected run](https://github.com/silentkernel604/packetforge/actions/runs/50121840449) passed on owner-dispatched disposable Linux runners. These checked kernel hooks and cleanup. The second added real iperf3 traffic across temporary network namespaces, using a local client namespace in place of management SSH. This establishes software functionality only. It supplies no cloud benchmark evidence. Local `make test` passed 46 tests and `python3 tests/dashboard_browser.py` verified baseline isolation and CSV metadata.

## Evidence and scope

The baseline at 6949862 on main passed `make test test-firewall test-benchmarks test-dashboard test-dpdk` with 33 Python tests. No repository AGENTS.md was present. [CI on 6d34358](https://github.com/silentkernel604/packetforge/actions/runs/49996620683) passed including browser, archive installation, offline draft and dependency checks. After 57bc5f6, local `make test` passed 41 tests, including the 26 in `make test-benchmarks`, and dashboard `go test -count=1 ./...` passed. See [CI history](https://github.com/silentkernel604/packetforge/actions/workflows/ci.yml) for subsequent revisions. Counts overlap.

Each entry lists principal paths and commits. Run `git show --stat SHA` for the complete file list. VERIFIED applies to the named environment only. IMPLEMENTED leaves a specific additional platform check open. No synthetic fixture, loopback run, VM observation or virtual PCAP rate establishes hardware capacity.

## Measurement and integration

### PF-001 · VERIFIED · Recompute scores
5bab0ae, 1841e7f, 57bc5f6. benchmarks/results.py, traffic.py, runner.py, trial-v1.schema.json and dashboard/measurement.go, validation.go, main.go reconcile directional counts, histograms, receiver intervals, offered load and derived rates before comparison or export. `make test-benchmarks` and dashboard `go test ./...` passed. The [contradictory case](../tests/fixtures/trials/invalid/contradictory.json) was rejected. Its counters imply 0.000512 Gbps, 0.001 Mpps and zero loss. The [contract](results-schema.md) explains tolerances and unverifiable history. Consistency cannot prove input authenticity.

### PF-002 · VERIFIED · Cross-language fixtures
5bab0ae, 57bc5f6. tests/test_benchmarks.py and dashboard/main_test.go consume the same [manifest](../tests/fixtures/trials/manifest.json). Both suites above passed all 32 synthetic decisions, including zero delivery, IMIX, bidirectional, capacity, TCP, smoke, XDP and secondary RSS evidence. Coverage is finite.

### PF-003 · VERIFIED · Run integrity
12cecc2. benchmarks/persistence.py, runner.py, dashboard/main.go and tests/test_runs.py implement atomic replacement, run states and membership checks. `make test` and `python3 tests/dashboard_browser.py` passed, including incomplete results and cancellation. [Persistence rules](results-schema.md) allow verified standalone historical records. A forced kill can leave diagnostic files or remote processes requiring inspection.

### PF-004 · VERIFIED · Automated checks
a7db317, 97f159d, 6d34358. .github/workflows/ci.yml, integration.yml, README.md and scripts/check-docs.py separate hosted checks and owner-approved privileged tests. `actionlint` and the linked main CI run passed. Pull request triggers were reviewed. The [lab workflow](../.github/workflows/integration.yml) has not been dispatched on a self-hosted runner.

## Observability and delivery

### PF-005 · IMPLEMENTED · Machine inventory
81cf8bf, e775163. cmd/packetforge/pf_inventory.py, benchmarks/runner.py, dashboard/app.jsx and tests/test_inspect_drops.py record local hardware and stable fingerprints and flag comparison differences. `make test` and `bash scripts/test-install.sh` passed including virtual inventory. Physical NIC reporting remains open. See [availability and privacy](inspect-and-drops.md).

### PF-006 · VERIFIED · Sampling accuracy
81cf8bf, 1841e7f. benchmarks/metrics.py, timeline.py, runner.py and tests/test_benchmarks.py track elapsed intervals, collector cost, missing data, resets and short tails. `make test-benchmarks` and `python3 tests/dashboard_browser.py` passed including historical samples and 64 CPUs. [Observer effect](validation/monitoring-overhead.md) still needs measurement under physical load.

### PF-007 · VERIFIED · Scoped packet drops
81cf8bf. cmd/packetforge/pf_drops.py, packetforge.py and tests/drop_trace.py distinguish device data from host tracepoint counts. `make test` passed. In a disposable Linux 6.12.117 VM, `python3 -B tests/drop_trace.py` observed NO_SOCKET 1 and SOCKET_RCVBUFF 30. Missing device counters displayed n/a. [Scopes overlap](inspect-and-drops.md). Other kernel and driver combinations remain untested.

### PF-008 · VERIFIED · Read-only diagnostics
ec406c1. cmd/packetforge/pf_doctor.py, packetforge.py and tests/test_runs.py add profiles, text, JSON, remediation and exit codes. `make test` and staged `packetforge doctor --profile monitor --json` passed. [Diagnostics](troubleshooting.md) cannot certify link isolation.

### PF-009 · VERIFIED · Version provenance
daab20d, ec406c1, 57bc5f6. VERSION, Makefiles, pf_version.py, dashboard/main.go, firewall, dpdk/main.c and manifests propagate the revision independently of schema 1. `make test-firewall test-dashboard test-dpdk` and `bash scripts/package.sh` passed including a [source export](release-process.md) without .git. Historical records may lack a build ID.

### PF-010 · VERIFIED · Dashboard
e775163. dashboard/app.jsx, style.css, history.go, main.go and tests/dashboard_browser.py expose live and historical measurements and exclusions. `make test-dashboard`, dashboard `go test -race ./...` and `python3 tests/dashboard_browser.py` passed including controls, CSV, demo isolation, comparison and high core counts. [Dashboard](../dashboard/README.md) tested in Chromium. External Grafana deployment remains untested.

### PF-011 · VERIFIED · Installation lifecycle
ec406c1. Makefile, scripts/install.py and scripts/test-install.sh track installed files. `bash scripts/test-install.sh` and `bash scripts/package.sh` passed including repeat installation, inspect, doctor, statistics-only monitor and uninstall preserving unrelated files. [Installation](installation.md) verified with temporary prefixes on Linux amd64. Optional binaries require separate builds.

### PF-012B · DEFERRED · Original physical forwarding evidence
def8016. [Hardware lab](validation/hardware-lab.md), docs/validation and scripts/lab-matrix.py document calibration, the physical matrix and offline evidence review. `python3 scripts/lab-matrix.py results` reported 45 missing entries. `make test-dpdk` passed 20 and 40 virtual frames. In the disposable VM, `python3 -B scripts/smoke.py --xdp` saw UDP in both monitors, `python3 -B tests/xdp_pair.py` recorded one redirect and delivery each way and `PF_TEST_KERNEL=1 /fw.test -test.v -test.run TestKernel` passed using a compiled firewall test binary. No calibrated generator or dedicated two-port physical DUT was available. Physical RSS spread, sustained performance, loss, overhead and sanitized evidence remain outstanding.

### PF-013 · VERIFIED · Defensive review
28ff260, ec406c1. [SECURITY.md](../SECURITY.md), cmd/packetforge/firewall/go.mod and go.sum document controls and update cilium/ebpf to 0.22.0. With Go 1.26.12, `govulncheck ./...` in both modules reported no reachable findings. Dashboard `npm audit --audit-level=high` passed. VM cleanup checks passed. Remote cleanup after connection loss and physical isolation require operator checks.

### PF-014 · VERIFIED · Documentation
28ff260. README.md, CHANGELOG.md and docs cover [quickstart](quickstart.md), methodology, compatibility, limitations and troubleshooting. `python3 scripts/check-docs.py` and `bash scripts/test-install.sh` passed. Internal links, JSON, schemas and YAML checked. External services and hardware examples were not exercised.

### PF-015 · IMPLEMENTED · Draft automation
47d1ef6, 6d34358. .github/workflows/release.yml and scripts/package.sh, draft.sh, test-draft.sh implement [tag verification and packaging](release-process.md). `bash scripts/package.sh` and `bash scripts/test-draft.sh` passed including SHA-256, extracted CLI installation, matching draft arguments and mismatched tag rejection. GitHub draft creation was simulated offline. A live release environment and owner authorization remain outstanding.

## Final release checklist

Checks refer to the environments above. Privileged payloads passed in the VM. The protected job also passed on hosted Linux. Physical evidence is outside the mandatory checklist.


### Measurement integrity

- [x] Derived measurements independently validated.
- [x] Python and Go validation parity.
- [x] Invalid results rejected consistently.
- [x] RSS evidence validated.
- [x] XDP evidence validated.
- [x] Smoke tests isolated.
- [x] Interrupted results handled safely.

### Platform functionality

- [x] Linux monitoring verified.
- [x] eBPF monitoring verified.
- [x] XDP forwarding verified.
- [x] DPDK forwarding verified.
- [x] Hardware inventory verified.
- [x] Kernel drop monitoring verified.
- [x] Live telemetry verified.
- [x] Dashboard verified.
- [x] Prometheus exports verified.

### Quality assurance

- [x] Python tests pass.
- [x] Go tests pass.
- [x] C tests pass.
- [x] BPF compilation passes.
- [x] Frontend production build passes.
- [x] DPDK PCAP tests pass.
- [x] Required privileged tests pass.
- [x] CI passes.
- [x] GCP reference documentation and static template validation completed.
- [ ] Authorized cloud VM functionality and performance verified.
- [ ] Supported cloud benchmark matrix reviewed with conditional limitations recorded.
- [x] Security review completed.

### Release engineering

- [x] Version management implemented.
- [x] Installation verified.
- [x] Uninstallation verified.
- [x] Documentation complete.
- [x] Changelog complete.
- [x] Release artifacts generated.
- [x] Checksums verified.
- [x] Release notes prepared.
- [x] Known limitations documented.

RC1 requires the protected integration check and review of the tested artifacts. RC2 adds the supported cloud matrix and resolution of regressions. Stable requires all mandatory evidence and explicit owner approval.
