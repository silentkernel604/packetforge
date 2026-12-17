# PacketForge dashboard

![Dashboard with simulated data](preview.png)

The Go server embeds a React client and serves a Prometheus endpoint. The client polls completed results every two seconds and live hardware every second. It shows the latest completed trial for each architecture with the same mode, engine, profile, duration, flow count and rate settings. Select an architecture to update the cards, per-core chart and packet sizes. Sparklines cover up to 24 trials. Export downloads all samples matching the selected workload. For medians use the [benchmark comparison CLI](../benchmarks/README.md).

## Build and open

From the repository root with Go 1.22+, Node 20+ and npm:

```sh
make dashboard
dashboard/packetforge-dashboard
```

Open http://127.0.0.1:8787 on the same host. The default mode reads trial JSON below results/. Choose Demo to view simulated data. Start demo animates examples locally without submitting jobs or exporting demo metrics to Prometheus. Set `-results PATH` to change the input and output directory or `-port 8888` to change the loopback port.

## Enable test controls

Only enable controls on a trusted, single-user lab host. The server listens on loopback without authentication. Any local user with HTTP access could trigger the configured test. Keep it private. The browser cannot supply command-line arguments.

Pass fixed [runner arguments](../benchmarks/README.md) after the separator. Omit the run verb and output path. The server creates a timestamped directory for each test. For a loopback smoke test, start `iperf3 -s -B 127.0.0.1` in another terminal, then run:

```sh
dashboard/packetforge-dashboard -results results/smoke -- linux --interfaces lo --no-bpf --iperf 127.0.0.1 --profiles tcp-single --seconds 5 --repeat 2
```

Start test launches the configured runner. Stop sends an interrupt to that process. Completed trials remain available. Watch the server terminal for runner errors. Stop a job before exiting the server. Choose **View loopback smoke tests** to inspect the results.

## Result types and live hardware

The default view, comparison dialog and forwarding export use only forwarding trials. A directory containing only smoke tests starts with empty forwarding cards. The separate diagnostic view has its own history and CSV export. Comparison is disabled there.

- `/api` returns forwarding trials in `rows` and diagnostics in `smoke_rows`. Each trial carries `loopback`. The dashboard also treats an interface named `lo` as loopback for older files. Files lacking both indicators retain their previous classification. Check ambiguous historical data before importing it.
- CSV includes `test_type`, `loopback`, peak CPU and RAM percentages, interval count and missed samples. The smoke export is named `packetforge-smoke.csv`.
- `/metrics` keeps forwarding series such as `packetforge_gbps{loopback="false"}` separate from `packetforge_smoke_gbps{loopback="true"}`. Reimport the bundled Grafana dashboard after upgrading. Its queries exclude old, unlabeled series that could contain smoke tests.
- `/live` serves the newest active [hardware interval](../benchmarks/README.md#hardware-timeline) under the results root. The browser shows up to 20 recent observations and expandable counters. If multiple runs overlap, only the most recently updated run appears. Samples expire after three seconds. Live readings are provisional and never enter the comparison or Prometheus trial metrics.

CPU usage is the mean of the reported core percentages. The size chart uses received TRex frame counts saved by the updated runner. Older files and TCP tests may lack these counts. Missing fields remain unavailable. TCP comparisons use Gbps. Results change when a trial file is written, so they can lag the running job.

## Grafana

1. Merge the scrape job in [prometheus.yml](grafana/prometheus.yml) into a Prometheus instance on the same host. Check http://127.0.0.1:8787/metrics for measured samples.
2. Configure that Prometheus instance as a Grafana data source.
3. In Grafana choose Dashboards → New → Import, upload [packetforge.json](grafana/packetforge.json), select the data source and import.

Grafana shows the latest trial per workload and architecture. Check the last trial timestamp for freshness. The React app owns test controls and CSV export. Grafana needs no access to those endpoints.

## Tests

Run `make test-dashboard` from the repository root. The Go tests use a local substitute process to verify control behavior without generating network traffic.
