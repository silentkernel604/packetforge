"""Turn two counter snapshots into one second-by-second sample."""
from .counters import DEVICE_DROPS, DROP_NAME, queue_key


def changes(a, b):
    """Increase of each counter present in both; resets are skipped."""
    return {k: v - a[k] for k, v in b.items() if k in a and v >= a[k]}


def nonzero(d):
    return {k: v for k, v in d.items() if v}


def queues(ethtool_delta, dt):
    """Per-queue rates and drops: {"rx": {"0": {...}}, "tx": {...}}."""
    out = {}
    for key, value in ethtool_delta.items():
        parsed = queue_key(key)
        if not parsed or not parsed[2]:
            continue
        direction, q, kind = parsed
        entry = out.setdefault(direction, {}).setdefault(str(q), {})
        if kind == "drops":
            entry["drops"] = entry.get("drops", 0) + value
        else:
            entry[kind + "_per_s"] = entry.get(kind + "_per_s", 0) + value / dt
    return out


def skew(rx):
    """How uneven receive load is across queues: busiest / mean, 1.0 = even.

    Uses packets where the driver counts them per queue, else bytes.
    """
    for metric in ("packets_per_s", "bytes_per_s"):
        values = [q[metric] for q in rx.values() if metric in q]
        if len(values) > 1 and sum(values) > 0:
            return max(values) * len(values) / sum(values)
    return None


def irq_rates(a, b, dt):
    """Interrupts per second for each queue IRQ, by CPU (nonzero only)."""
    out = {}
    for irq, counts in b.items():
        per_cpu = nonzero({c: (n - a[irq][c]) / dt for c, n in counts.items()
                           if irq in a and c in a[irq] and n >= a[irq][c]})
        if per_cpu:
            out[irq] = per_cpu
    return out


def interface(a, b, dt):
    stats = changes(a["stats"], b["stats"])
    ethtool = changes(a["ethtool"], b["ethtool"])
    drops = {k: stats[k] for k in DEVICE_DROPS if stats.get(k)}
    for key, value in ethtool.items():
        if value and DROP_NAME.search(key) and not queue_key(key):
            drops["ethtool:" + key] = value
    q = queues(ethtool, dt)
    for direction, entries in q.items():
        for name, entry in entries.items():
            if entry.get("drops"):
                drops[f"queue:{direction}-{name}"] = entry["drops"]
    return dict(
        rx_bps=stats.get("rx_bytes", 0) * 8 / dt, tx_bps=stats.get("tx_bytes", 0) * 8 / dt,
        rx_pps=stats.get("rx_packets", 0) / dt, tx_pps=stats.get("tx_packets", 0) / dt,
        drops=drops, queues=q or None, queue_skew=skew(q.get("rx", {})))


def cpus(a, b, dt):
    out = {}
    for cpu, (total, idle, irq, soft) in b["cpu"].items():
        if cpu not in a["cpu"]:
            continue
        t0, i0, irq0, s0 = a["cpu"][cpu]
        ticks = total - t0
        if ticks <= 0:
            continue
        row = dict(busy=100 * (1 - (idle - i0) / ticks), softirq=100 * (soft - s0) / ticks,
                   irq=100 * (irq - irq0) / ticks)
        if cpu in a["net_rx"] and cpu in b["net_rx"]:
            row["net_rx_per_s"] = (b["net_rx"][cpu] - a["net_rx"][cpu]) / dt
        if cpu in a["softnet"] and cpu in b["softnet"]:
            (d0, q0), (d1, q1) = a["softnet"][cpu], b["softnet"][cpu]
            row["backlog_drops"] = max(0, d1 - d0)
            row["squeezed"] = max(0, q1 - q0)
        out[cpu] = {k: round(v, 1) if isinstance(v, float) else v for k, v in row.items()}
    return out


def sample(a, b, origin):
    """One sample covering the time between snapshots a and b."""
    dt = b["time"] - a["time"]
    if dt <= 0:
        raise ValueError("snapshots out of order")
    reasons = None
    if a.get("reasons") is not None and b.get("reasons") is not None:
        reasons = nonzero(changes(a["reasons"], b["reasons"]))
    return dict(
        t=round(b["time"] - origin, 3), dt=round(dt, 3),
        ifaces={i: interface(a["ifaces"][i], b["ifaces"][i], dt) for i in b["ifaces"]},
        irqs={i: irq_rates(a["irqs"].get(i, {}), b["irqs"][i], dt) for i in b["irqs"]},
        cpus=cpus(a, b, dt),
        drop_reasons=reasons,
        conntrack=b.get("conntrack"),
    )
