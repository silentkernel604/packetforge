"""Show samples on a terminal and point at where throughput was lost."""
import statistics


def mbps(bps):
    return f"{bps / 1e6:,.0f}" if bps >= 1e6 or bps == 0 else f"{bps / 1e6:.2f}"


def busiest(cpus):
    if not cpus:
        return None, {}
    cpu = max(cpus, key=lambda c: (cpus[c]["busy"], cpus[c]["softirq"]))
    return cpu, cpus[cpu]


def all_drops(s):
    """{"where:counter": n} for every loss counter that moved in a sample."""
    out = {}
    for iface, d in s["ifaces"].items():
        for k, v in d["drops"].items():
            out[f"{iface} {k}"] = v
    for cpu, c in s["cpus"].items():
        if c.get("backlog_drops"):
            out[f"cpu{cpu} backlog"] = c["backlog_drops"]
    for reason, n in (s.get("drop_reasons") or {}).items():
        out[f"kernel {reason}"] = n
    return out


def throughput(s):
    """The transfer's goodput if iperf3 reported it, else the busiest
    interface's receive rate."""
    if s.get("transfer"):
        return s["transfer"]["bps"]
    return max((d["rx_bps"] for d in s["ifaces"].values()), default=0)


HEADER = "     t  transfer   retr │ {ifaces} │ busiest cpu  busy softirq │ rxq skew │ drops"


def header(ifaces):
    return HEADER.format(ifaces="  ".join(f"{i[:10]:>10} rx/tx Mbps" for i in ifaces))


def line(s):
    t = s.get("transfer")
    transfer = f"{mbps(t['bps']):>8}" if t else f"{'':>8}"
    retr = f"{t['retransmits']:>6}" if t and t.get("retransmits") is not None else f"{'':>6}"
    ifaces = "  ".join(f"{mbps(d['rx_bps']):>10}/{mbps(d['tx_bps']):<10}" for d in s["ifaces"].values())
    cpu, c = busiest(s["cpus"])
    core = f"cpu{cpu:<4} {c['busy']:5.0f}% {c['softirq']:6.0f}%" if cpu is not None else ""
    skews = [d["queue_skew"] for d in s["ifaces"].values() if d["queue_skew"]]
    skew = f"{max(skews):8.1f}" if skews else f"{'':>8}"
    drops = all_drops(s)
    top = ", ".join(f"{k}={v:,}" for k, v in sorted(drops.items(), key=lambda kv: -kv[1])[:2])
    more = f" +{len(drops) - 2}" if len(drops) > 2 else ""
    return f"{s['t']:6.1f} {transfer} {retr} │ {ifaces} │ {core:<25} │ {skew} │ {top}{more}"


def screen(s):
    """Full view of one sample, for `watch`."""
    rows = [f"PACKETFORGE   t={s['t']:.0f}s   window {s['dt']:.2f}s", ""]
    rows.append(f"{'INTERFACE':<12} {'RX Mbps':>10} {'TX Mbps':>10} {'RX pps':>12} {'TX pps':>12}")
    for name, d in s["ifaces"].items():
        rows.append(f"{name:<12} {mbps(d['rx_bps']):>10} {mbps(d['tx_bps']):>10} "
                    f"{d['rx_pps']:>12,.0f} {d['tx_pps']:>12,.0f}")
    for name, d in s["ifaces"].items():
        rx = (d["queues"] or {}).get("rx", {})
        metric = next((m for m in ("packets_per_s", "bytes_per_s") if any(m in q for q in rx.values())), None)
        if metric:
            total = sum(q.get(metric, 0) for q in rx.values()) or 1
            cells = [f"{q}:{100 * v.get(metric, 0) / total:3.0f}%" for q, v in sorted(rx.items(), key=lambda kv: int(kv[0]))]
            skew = f"   busiest/mean {d['queue_skew']:.1f}" if d["queue_skew"] else ""
            rows += ["", f"RX QUEUES {name} ({metric.split('_')[0]}){skew}", "  " + "  ".join(cells)]
        irqs = s["irqs"].get(name)
        if irqs:
            rows += ["", f"QUEUE INTERRUPTS {name} (per second, by cpu)"]
            for irq, per_cpu in sorted(irqs.items(), key=lambda kv: -sum(kv[1].values()))[:8]:
                cells = "  ".join(f"cpu{c}={n:,.0f}" for c, n in sorted(per_cpu.items(), key=lambda kv: -kv[1])[:4])
                rows.append(f"  {irq.split(':', 1)[1]:<24} {cells}")
    rows += ["", f"{'CPU':<6} {'busy':>6} {'softirq':>8} {'irq':>6} {'NET_RX/s':>10} {'squeezed':>9} {'backlog drops':>14}"]
    for cpu, c in sorted(s["cpus"].items(), key=lambda kv: int(kv[0])):
        rows.append(f"cpu{cpu:<3} {c['busy']:5.0f}% {c['softirq']:7.0f}% {c['irq']:5.0f}% "
                    f"{c.get('net_rx_per_s', 0):>10,.0f} {c.get('squeezed', 0):>9,} {c.get('backlog_drops', 0):>14,}")
    rows += ["", "DROPS THIS SECOND"]
    drops = all_drops(s)
    rows += [f"  {k:<44} {v:>10,}" for k, v in sorted(drops.items(), key=lambda kv: -kv[1])] or ["  none"]
    if s.get("drop_reasons") is None:
        rows.append("  (kernel drop reasons off: run as root, or see `packetforge doctor`)")
    if s.get("conntrack"):
        n, limit = s["conntrack"]
        rows.append(f"\nCONNTRACK  {n:,} of {limit:,} entries ({100 * n / limit:.0f}%)")
    return "\n".join(rows)


def findings(samples):
    """Plain statements about where throughput went, most specific first."""
    if not samples:
        return ["No samples."]
    out = []
    n = len(samples)
    rates = [throughput(s) for s in samples]
    # Ignore the first and last second, which are usually partial.
    steady = rates[1:-1] if n > 3 else rates
    median = statistics.median(steady) if steady else 0
    low = [s for s, r in zip(samples, rates) if median and r < median / 2 and s not in (samples[0], samples[-1])]
    source = "transfer goodput" if any(s.get("transfer") for s in samples) else "receive rate"
    out.append(f"Median {source}: {mbps(median)} Mbps over {n} samples.")
    if low:
        when = ", ".join(f"{s['t']:.0f}s" for s in low[:10]) + (" ..." if len(low) > 10 else "")
        out.append(f"Throughput fell below half the median in {len(low)} samples (t = {when}).")

    # Cores. A core near 100% while others idle caps a single queue's flow.
    hot = {}
    for s in samples:
        for cpu, c in s["cpus"].items():
            if c["busy"] >= 90:
                hot.setdefault(cpu, []).append(c)
    for cpu, rows in sorted(hot.items(), key=lambda kv: -len(kv[1])):
        soft = statistics.mean(r["softirq"] for r in rows)
        where = (f"on average {soft:.0f}% of its time in softirq (packet processing)" if soft >= 30
                 else "mostly outside softirq (not packet processing)")
        out.append(f"cpu{cpu} was at least 90% busy in {len(rows)} of {n} samples, {where}.")

    # Where packet processing ran.
    net_rx = {}
    for s in samples:
        for cpu, c in s["cpus"].items():
            net_rx[cpu] = net_rx.get(cpu, 0) + c.get("net_rx_per_s", 0) * s["dt"]
    total = sum(net_rx.values())
    if total and len(net_rx) > 1:
        cpu = max(net_rx, key=net_rx.get)
        if net_rx[cpu] / total >= 0.8:
            out.append(f"cpu{cpu} ran {100 * net_rx[cpu] / total:.0f}% of receive softirqs (NET_RX): "
                       "packet processing is not spread across cores. Check RSS, queue count and IRQ affinity.")

    # Queues.
    for iface in samples[0]["ifaces"]:
        skews = [s["ifaces"][iface]["queue_skew"] for s in samples if s["ifaces"][iface]["queue_skew"]]
        if skews and statistics.median(skews) >= 2:
            out.append(f"{iface}: receive load uneven across queues, busiest queue at "
                       f"{statistics.median(skews):.1f}x the mean. Few flows, or RSS hashing on too few fields.")
        irq_cpu = {}
        for s in samples:
            for per_cpu in s["irqs"].get(iface, {}).values():
                for cpu, rate in per_cpu.items():
                    irq_cpu[cpu] = irq_cpu.get(cpu, 0) + rate * s["dt"]
        irq_total = sum(irq_cpu.values())
        if irq_total and len(samples[0]["cpus"]) > 1:
            cpu = max(irq_cpu, key=irq_cpu.get)
            if irq_cpu[cpu] / irq_total >= 0.9:
                out.append(f"{iface}: {100 * irq_cpu[cpu] / irq_total:.0f}% of its queue interrupts went to cpu{cpu}.")

    # Budget and backlog.
    squeezed = {cpu: sum(s["cpus"][cpu].get("squeezed", 0) for s in samples if cpu in s["cpus"]) for cpu in samples[-1]["cpus"]}
    if any(squeezed.values()):
        cells = ", ".join(f"cpu{c}: {v:,}" for c, v in squeezed.items() if v)
        out.append(f"Softirq ran out of budget before the queues were empty ({cells}). "
                   "See net.core.netdev_budget and netdev_budget_usecs.")

    # Drops, every counter, with when they happened.
    totals, seconds = {}, {}
    for s in samples:
        for k, v in all_drops(s).items():
            totals[k] = totals.get(k, 0) + v
            seconds.setdefault(k, []).append(s["t"])
    if totals:
        out.append("Drops, by counter (counters can overlap; don't add them up):")
        for k, v in sorted(totals.items(), key=lambda kv: -kv[1]):
            ts = seconds[k]
            in_low = sum(1 for s in low if s["t"] in ts)
            note = f", {in_low} of them in low-throughput samples" if low else ""
            out.append(f"  {k:<44} {v:>12,}  in {len(ts)} samples{note}")
    else:
        out.append("No drop counter moved.")
    if all(s.get("drop_reasons") is None for s in samples):
        out.append("Kernel drop reasons were not traced (needs root).")

    retrans = [s["transfer"]["retransmits"] for s in samples
               if s.get("transfer") and s["transfer"].get("retransmits") is not None]
    if retrans and sum(retrans):
        out.append(f"TCP retransmitted {sum(retrans):,} segments; the sender saw loss or reordering on the path.")

    track = [s["conntrack"] for s in samples if s.get("conntrack")]
    if track:
        peak, limit = max(track)
        if peak >= 0.9 * limit:
            out.append(f"Connection tracking reached {peak:,} of {limit:,} entries; new flows may be dropped.")
    return out


def summary(samples, transfer=None):
    rows = ["", "WHERE THROUGHPUT WENT"]
    rows += ["  " + f for f in findings(samples)]
    if transfer:
        bits = []
        if transfer.get("received_bps") is not None:
            bits.append(f"{mbps(transfer['received_bps'])} Mbps received")
        if transfer.get("retransmits") is not None:
            bits.append(f"{transfer['retransmits']:,} retransmits")
        rows.append("  iperf3 total: " + ", ".join(bits))
    return "\n".join(rows)
