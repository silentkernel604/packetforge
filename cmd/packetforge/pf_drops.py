"""Keep device, softnet and host tracepoint observations separate."""
import re
from contextlib import ExitStack, contextmanager
from pathlib import Path

from pf_inventory import command, integer, read

BINS = 257


def layout(text):
    match = re.search(r"field:[^;]*\breason;\s*offset:(\d+);\s*size:4;", text)
    names = {int(n, 0): name.removeprefix("SKB_DROP_REASON_")
             for n, name in re.findall(r'\{\s*(0x[\da-fA-F]+|\d+)\s*,\s*"([A-Z0-9_]+)"\s*\}', text)}
    if not match or int(match[1]) not in (20, 24, 28, 36) or not names:
        raise OSError("unsupported skb:kfree_skb reason layout or symbols")
    return int(match[1]), names


@contextmanager
def trace(attach, enabled=True):
    with ExitStack() as stack:
        try:
            if not enabled:
                raise OSError("tracing disabled")
            text = (read("/sys/kernel/tracing/events/skb/kfree_skb/format")
                    or read("/sys/kernel/debug/tracing/events/skb/kfree_skb/format"))
            if not text:
                raise OSError("skb:kfree_skb unavailable. Check tracefs access or use --stats-only")
            offset, names = layout(text)
            sample = stack.enter_context(attach(None, reason_offset=offset))
        except OSError as exc:
            message = str(exc)
            yield lambda: {"unavailable": message}
            return

        def snapshot():
            try:
                raw = sample()
            except OSError as exc:
                return {"unavailable": str(exc)}
            counts = {}
            for i in range(BINS):
                name = names.get(i, "OTHER_CODE" if i == 256 else f"CODE_{i}")
                if name in ("NOT_DROPPED_YET", "CONSUMED", "MAX"):
                    continue
                counts[name] = sum(raw[i::BINS])
            return {"counts": counts}
        yield snapshot


def host_snapshot(sample):
    text = read("/proc/net/softnet_stat")
    try:
        backlog = [int(line.split()[1], 16) for line in text.splitlines()] if text else None
    except (IndexError, ValueError):
        backlog = None
    return dict(backlog=backlog, trace=sample())


def device_snapshot(root):
    name = root.name
    missed = integer(root/"statistics/rx_missed_errors")
    values = {} if missed is None else {name+"/rx_missed_errors": missed}
    stats = command("ethtool", "-S", name) or ""
    for key, n in re.findall(r"^\s*([^:\n]+):\s*(\d+)$", stats, re.M):
        values[f"{name}/driver/{key}"] = int(n)
    return values


def change(a, b, key):
    if key in a and key in b and b[key] >= a[key]:
        return b[key]-a[key]
    return None


def report(before, after, nic, dpdk=False):
    first, last = before["backlog"], after["backlog"]
    backlog = None
    if first and last and len(first) == len(last) and all(y >= x for x,y in zip(first,last)):
        backlog = sum(last)-sum(first)
    a = before["trace"].get("counts", {})
    b = after["trace"].get("counts", {})
    reasons = {k: change(a,b,k) for k in b}
    unknown = None
    if reasons and None not in reasons.values():
        unknown = sum(v for k,v in reasons.items()
                      if k in ("NOT_SPECIFIED","OTHER_CODE") or k.startswith("CODE_"))
    missed = {k:v for k,v in nic.items() if k.endswith("/stats/imissed" if dpdk else "/rx_missed_errors")
              and (dpdk or (k.count("/") == 1 and not k.startswith("lo/")))}
    queues = {k:v for k,v in nic.items() if re.fullmatch(
        r"[^/]+/(?:driver|xstats)/rx[_-]?(?:queue[_-]?|q)?\d+[_-](?:drops?|dropped|discards?)", k, re.I)}
    driver = {k:v for k,v in nic.items() if re.fullmatch(
        r"[^/]+/(?:driver|xstats)/(?:rx|tx)_(?:dropped|drops|discards|no_buffer_count)",k,re.I)}
    return dict(driver_drops=driver or None,nic_missed=missed or None, rx_queue_drops=queues or None,
                host_backlog=backlog, host_netfilter=reasons.get("NETFILTER_DROP"),
                host_socket_rcvbuff=reasons.get("SOCKET_RCVBUFF"), host_unknown=unknown,
                host_reasons={k:v for k,v in reasons.items() if v} if a and b else None,
                trace_unavailable=after["trace"].get("unavailable") or before["trace"].get("unavailable"))


def render(data):
    rows = ["", "PACKET DROP ANALYSIS   /   scopes overlap"]
    for label,key in (("NIC missed packets","nic_missed"), ("Driver drops","driver_drops"), ("RX queue drops","rx_queue_drops"),
                      ("Kernel backlog","host_backlog"), ("Firewall (Netfilter)","host_netfilter"),
                      ("Socket receive buffer","host_socket_rcvbuff"), ("Unknown reason","host_unknown")):
        value = data[key]
        scope = "host" if key.startswith("host_") else "device"
        if isinstance(value, dict):
            value = ", ".join(f"{k}={n:,}" for k,n in value.items())
        elif value is not None:
            value = f"{value:,}"
        rows.append(f"{label:<24} {scope:<7} {value if value is not None else 'n/a'}")
    if data["trace_unavailable"]:
        rows.append("Kernel reasons unavailable · "+data["trace_unavailable"])
    for name, n in sorted((data["host_reasons"] or {}).items(), key=lambda item: -item[1]):
        rows.append(f"  {name:<30} {n:,}")
    return "\n".join(rows)
