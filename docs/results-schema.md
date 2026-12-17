# Measurement contract

The [trial schema](../benchmarks/trial-v1.schema.json) uses integer version 1 independently of the application version. [Shared synthetic cases](../tests/fixtures/trials/manifest.json) exercise Python and Go. Readers also enforce relationships that JSON Schema cannot express.

TRex uses the configured generator duration. Require positive sent counts, nonnegative received counts, exact directional sums, no overdelivery, profile-specific received frame counts and matching totals. For IMIX use each actual received size count. Let N be received packets, S sent packets, B summed frame bytes and T seconds.

| Field | Computation |
| --- | --- |
| loss_pct | 100 × (S − N) / S |
| mpps | N / T / 1,000,000 |
| gbps | 8 × B / T / 1,000,000,000 |
| wire_gbps | 8 × (B + 20 × N) / T / 1,000,000,000 |

Each offered direction must meet its PPS target within 0.5%. Higher-load trials additionally check transmitted frame histograms and per-port wire targets. Only loss-free repeats at a compliant load can advance capacity. For iperf3, verify `parallel`, `receiver_seconds`, `receiver_bps` and delivered bytes in each direction. Sum the receiver bitrates divided by one billion. Derived values use the larger of an absolute tolerance of 1e-12 and a relative tolerance of 1e-6. Counters must agree exactly.

The run manifest moves from created through preflight and running, then completed, cancelled, failed or inconclusive. Only a verified completed run may contribute its listed completed files. JSON publication uses a same-directory temporary file and atomic replacement. Partial JSONL is diagnostic. Keep the configuration and inventory beside each run. Pre-manifest standalone schema-1 files remain readable if they contain sufficient evidence. Unversioned or incomplete historical files remain available as raw diagnostics. Rerun them to obtain verified scores. A schema and manifest validate consistency, not the authenticity of submitted data.

## Environment extension to version 1

`environment` is additive. Historical rows without it are classified as unknown or loopback using their existing flag. New functional runs can specify `--environment virtual-lab` or `--environment physical`. Unspecified functional hardware remains unknown. The dedicated lab manifest selects physical and a private cloud manifest selects cloud-vm. Loopback takes precedence. An environment label is a declaration, not proof of hardware provenance.

Cloud rows require network_path, stream_mbps, budget_mbps, interfaces and cloud_proof. The optional configured_ceiling_mbps field is null when unknown. Bound endpoint addresses, observed devices and RX/TX byte deltas establish consistency with the selected path. UDP uses sent datagrams and receiver bytes divided by 1200 for delivered datagrams. Recompute loss from their difference and goodput from receiver bytes and receiver seconds. The runner rejects zero delivery for cloud path verification. No Ethernet wire rate is derived.

The CLI excludes direct baselines from architecture comparison. The dashboard separates them by path and disables comparison. Prometheus uses packetforge_baseline_ for direct samples, packetforge_smoke_ for loopback and environment labels for forwarding. Exported reports keep different environments, budgets, paths and ceilings separate.
