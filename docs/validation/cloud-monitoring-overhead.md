# Observer cost in a cloud guest

Hold image, vCPU count, placement, path, duration, target, profile and repeat count fixed. Warm up once. Alternate minimal, standard and detailed monitoring in randomized or reversed order for at least three matched sets. Use new directories and the same sampling interval. Record entry and exit inventories and competing workload. For detailed collection verify BPF probes and drop tracing actually attached. Record degraded runs separately.

Report receiver goodput, UDP loss, CPU utilization per core, RAM, sample count, missed deadlines, errors and collection time for each run. For each pair calculate 100 × (minimal goodput − detailed goodput) / minimal goodput when the denominator is positive. Report signed differences, median and range. Compare CPU and RAM in percentage points. Repeat for standard monitoring. Minimal mode still takes snapshots. The difference measures incremental overhead. Collection wall time alone cannot establish CPU cost.

If placement changes, the guest is throttled, observations are missing or variation overwhelms the difference, report inconclusive and repeat. Record an independent no-monitor baseline where available. No overhead figure has yet been measured in the reference lab.
