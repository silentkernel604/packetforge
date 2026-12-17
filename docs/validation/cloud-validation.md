# PF-012A · Cloud VM acceptance

Stable v1.0 requires a real, authorized VM lab and the [supported matrix](cloud-benchmark-matrix.md). An isolated namespace run validates software behavior only. A physical line-rate claim requires the independent [PF-012B protocol](methodology.md).

## Before traffic

1. Obtain the owner's approval for the project, private endpoint addresses, time window, aggregate target and total data allowance. Record the source of any VM bandwidth limit. Leave an unknown ceiling null. Budget payload and protocol overhead separately.
2. Follow the [GCP reference](gcp-reference-lab.md) and [route checks](gcp-networking.md), or document equivalent isolation on another provider. Keep the DUT dedicated to this path. Confirm private management SSH works in batch mode for the user running the test.
3. On each VM save `packetforge inspect --output inventory.json` and `packetforge doctor --profile monitor --json`. Record unavailable fields. Verify guest identity against the approved project. Keep private copies of the session evidence.

## Example configuration

These illustrative files require local review. Save direct.json on the client and routed.json on the DUT with actual interface names. The optional ceiling is an operator-recorded external constraint. Use null when the provider gives no applicable numeric limit.

```json
{"isolated":true,"path":"direct","interfaces":["ens6"],"source":"10.83.0.10","server":"10.83.0.30","budget_mbps":20,"configured_ceiling_mbps":null}
```

```json
{"isolated":true,"path":"routed","interfaces":["ens5","ens6"],"source":"10.81.0.10","server":"10.82.0.30","client":"10.80.0.10","budget_mbps":20,"configured_ceiling_mbps":null}
```

Start the corresponding server listener. From the source checkout, run the baseline on the client. Run the routed sequence on the DUT. Each output directory must be new.

```sh
python3 benchmarks/runner.py run linux --cloud direct.json --interfaces ens6 \
  --iperf 10.83.0.30 --profiles tcp-single --stream-mbps 5 --seconds 10 \
  --repeat 3 --monitoring standard --output results/direct-single

for profile in tcp-single tcp-multiple tcp-bidirectional udp-single; do
  python3 benchmarks/runner.py run linux --cloud routed.json --interfaces ens5 ens6 \
    --client 10.80.0.10 --iperf 10.82.0.30 --profiles "$profile" --stream-mbps 5 \
    --seconds 10 --repeat 3 --monitoring standard --output "results/routed-$profile" || break
done
```

Repeat the baseline for each matched profile. The example targets 5, 20, 10 and 5 aggregate Mbps respectively. With the four profiles in both paths the nominal total is 300 MB of application data before additional tests and overhead. Each invocation accepts one profile, 1–60 seconds and 1–10 repeats. The explicit integer budget covers all streams and active directions and cannot exceed the configured ceiling or 10,000 Mbps. iperf3 pacing controls offered payload. Bursts, management traffic, ACKs and retransmissions can increase actual usage. The runner does not enforce a billing limit. Never set a budget from a reported vNIC speed.

The runner binds the source IP, verifies connected addresses, checks guest routes on both sides of the interval and requires positive end-to-end delivery. Routed checks require forwarding enabled and consistent byte deltas on both DUT ports in RX/TX order. Each active payload direction must fit its associated counters. A baseline observes the client. An inconclusive route, reset or missing proof invalidates the measurement. Inspect original evidence for unrelated traffic before accepting any run.

Use `python3 benchmarks/runner.py compare results/routed-tcp-single` for forwarding CSV. Inspect baseline JSON or select the direct profile in the dashboard and export its CSV separately. Keep manifests, configurations, inventories, JSONL samples and raw results together. Review [measurement limits](cloud-limitations.md) before sharing.
