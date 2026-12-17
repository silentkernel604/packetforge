# Security policy and review

Report security issues privately through [GitHub private reporting](https://github.com/silentkernel604/packetforge/security/advisories/new) if enabled. Otherwise contact the maintainer privately through their GitHub profile for a secure channel. Do not post exploit details, credentials or private benchmark data in public issues.

## Lab boundaries

Use dedicated hardware, an independent management path, trusted input directories and a single-user account. Stats-only monitoring and discovery normally work without root. Loading programs typically needs CAP_BPF or legacy CAP_SYS_ADMIN. Tracing may require CAP_PERFMON, packet sockets need CAP_NET_RAW and XDP attachment requires CAP_NET_ADMIN. Kernel policy and namespaces can impose additional restrictions. Use the minimum privileges allowed by the host. Do not grant ambient capabilities to a general Python interpreter.

## Defensive review for the beta

- **Device ownership.** XDP uses temporary links with ownership checks. Stop via SIGINT or SIGTERM and check interface state. Socket filters expire on close. No automatic interface rebinding, permanent firewall edits or sysctl changes. The optional firewall applies only the specified policy while attached.
- **Controls.** The Go dashboard binds loopback, checks Host and requires an explicit startup configuration, POST and a custom header. Controls serialize runs per process. There is no authentication. Other local processes can invoke enabled controls. Avoid port forwarding, shared hosts and running the dashboard as root.
- **Commands.** Generator addresses use validated lab IPv4 inputs. SSH runs a fixed iperf3 command with batch mode, bounded rates and an argument terminator. Keep normal host-key verification enabled. The server uses argument arrays. Stop interrupts its process group. Check remote port state independently after network failures or SIGKILL.
- **Files.** Use an owner-controlled prefix, source tree, PATH, telemetry socket and new result directories. Trial publication uses private temporary files and atomic renames. The dashboard derives history paths from discovered trials. Do not import untrusted writable directories. A malicious local writer can falsify evidence or race filesystem checks. Keep logs and inventories private.
- **Supply chain.** CI verifies npm lockfile installation, npm audit and govulncheck. The firewall uses cilium/ebpf 0.22.0 for the GO-2026-6238 fix. Build with patched Go. Only reviewed owner-dispatched main may run the lab workflow. Restrict the disposable runner group to that workflow and require environment approval before registration. Never expose a privileged self-hosted runner to public PR jobs.
- **Privacy.** Inventory uses selected local fields. No cloud metadata requests or SSH credentials belong in configuration snapshots. Treat infrastructure names, IRQ mappings and cloud placement as sensitive. Review [inventory guidance](docs/inspect-and-drops.md).

The review covers repository behavior and automated dependency checks. Physical isolation, driver firmware, cloud tenancy and remote SSH cleanup require lab verification.
