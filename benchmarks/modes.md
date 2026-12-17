# Benchmark modes for a dedicated 10 GbE lab

[Runner setup and topology](README.md) · [Lab manifest template](profiles/lab.example.json)

| Mode | Question | Controls |
| --- | --- | --- |
| functional (default) | Does the path work? | 120–12,000 PPS per direction, 10 Mbps per TCP stream, 8 flows in multiple, 1–60 seconds, 1–10 repeats |
| sustained | Can the path hold a specified load? | One profile, fixed TRex percentage or TCP Mbps per stream, 5–300 seconds, 1–20 repeats |
| capacity | What is the highest tested loss-free load? | One TRex profile, whole percentages, 5–300 seconds per trial, 2–20 repeats per step |

The two lab modes support 2–64 UDP flows for the multiple profile. Load is divided among flows. A one-hour traffic budget covers the planned trial time, counting eight potential steps for capacity. Setup, two-second preflights and drain time are additional. Run one controller at a time.

## Check the math first

```sh
python3 benchmarks/runner.py plan --percent 100
```

This prints an offline plan. Ethernet frame sizes include the FCS. Add 8 bytes for preamble and start delimiter and 12 byte-times for the gap between frames. At 10 GbE the theoretical rate for 64-byte frames is floor(10,000,000,000 / (84 × 8)) = **14,880,952 PPS**. At 12,000 PPS the equivalent wire load is 8.064 Mbps or 0.08064% of line rate. IMIX uses the packet-weighted average length.

Targets apply per direction. Bidirectional aggregate wire throughput can approach 20 Gbps. The dashboard throughput card still shows received frame Gbps. Use wire_gbps in JSON or CSV for the wire-time equivalent. Calculations use frame counts, nominal lengths and requested duration. They are estimates and exclude link encoding overhead.

## Enable a lab run

1. Physically isolate the forwarding pair and both traffic endpoints from production. Use a separate management path. Confirm there is no loop or external route. Keep independent console access.
2. Copy profiles/lab.example.json to a private file outside the repository. Configure the two DUT interfaces in order or the DPDK socket. Enter the actual TRex management address and source MACs for ports 0 and 1, or the SSH client and TCP server addresses.
3. Set max_percent to the approved per-direction ceiling, from 1 through 100. The example starts at 10. Set isolated to true only after checking the topology. This is an operator declaration. The runner cannot detect physical isolation.
4. Run functional validation first. The controller also checks bidirectional delivery before every measured lab trial. TRex requires two empty, up, 10 GbE ports matching the recorded MACs. The runner never acquires by force. Use Ctrl+C to stop. Verify port state at the generator before restarting after an interruption.

Examples assume the repository root and a verified lab manifest at /etc/packetforge/lab.json. Only the workload matching the actual topology should be enabled.

```sh
# Fixed-load trial at 5% of line rate per direction
python3 benchmarks/runner.py run linux --interfaces lab0 lab1 \
  --mode sustained --lab /etc/packetforge/lab.json --trex 192.168.50.10 \
  --profiles multiple --flows 16 --percent 5 --seconds 90 --repeat 3 \
  --output results/linux-sustained

# Search up to the local manifest ceiling
python3 benchmarks/runner.py run dpdk --mode capacity \
  --lab /etc/packetforge/lab.json --trex 192.168.50.10 \
  --profiles 64 --seconds 30 --repeat 3 --output results/dpdk-capacity
```

For XDP substitute `xdp --forward --interfaces lab0 lab1` for the architecture and use a new output directory. Follow the [XDP checks](README.md#xdp-acceptance-checks). A failed path check stops the run, even during capacity search.

For sustained TCP, use the [two-host iperf3 setup](README.md#tcp-goodput) with `--mode sustained --lab /etc/packetforge/lab.json --profiles tcp-single --tcp-mbps 50`. The sum of configured TCP stream rates per direction must fit within the manifest budget. This is an application pacing target. TCP headers and retransmissions can increase physical utilization. TCP goodput cannot establish zero-loss forwarding capacity.

## Read the search

The search starts midway between zero and the ceiling. Each step repeats the same offered load. An increase requires zero missing packets across **every** repeat. Any loss lowers the upper bound. The search assumes loss is monotonic and stops at one percentage point resolution.

- Each TRex port must transmit within 0.5% relative error of the requested wire rate. A miss halts the search with inconclusive_load. Off-target trials stay on disk for diagnosis and are excluded from the comparison CSV and dashboard.
- capacity.json records the search steps and highest_verified, including the requested percentage, requested PPS per direction and median measured aggregate wire Gbps and Mpps. A null value means no step was verified. An earlier successful step remains a lower bound after an inconclusive result.
- A passing ceiling establishes performance only up to the achieved load. Check tx_wire_gbps_by_port and tx_pps_by_port in the individual files before claiming line rate. A 100% request can pass the tolerance while the actual rate is slightly lower.
- Lab TRex trials use flow counters. Functional trials retain latency tagging. Lab latency can be unavailable. Check generator CPU, NIC error counters, flow-statistics support and direct back-to-back generator calibration before attributing loss to the DUT.
- Compare matching settings across paths. Different searches can visit different steps. Compare their summary files separately and run sustained trials at common rates for direct comparisons. These are finite, empirical measurements with no claim of RFC certification.
