"""Read iperf3's per-second results and line them up with the samples.

`packetforge run` accepts either iperf3 output format:

- `--json-stream` (iperf3 3.17+): one JSON event per line, as each second
  ends. PacketForge timestamps each line when it arrives, so alignment with
  the samples is as good as the path from iperf3 to PacketForge.
- `-J`: one JSON document at the end. Its intervals are placed so that the
  last one ends when the document arrives, which is accurate to a fraction
  of a second.
"""
import json


def interval_totals(data):
    """(seconds, bits/s, retransmits or None) for one iperf3 interval."""
    sums = [data[k] for k in ("sum", "sum_bidir_reverse") if k in data]
    if not sums:
        return None
    retrans = [s["retransmits"] for s in sums if "retransmits" in s]
    return (sums[0]["seconds"], sum(s["bits_per_second"] for s in sums),
            sum(retrans) if retrans else None)


def parse(lines, arrivals, end_time):
    """Intervals as dicts with start/end in PacketForge time.

    lines: stdout lines; arrivals: time each line arrived; end_time: when
    the test ended (for -J). Returns ([intervals], summary) or ([], None) if the
    output isn't iperf3 JSON.
    """
    intervals, end = [], None
    events = []
    for line, at in zip(lines, arrivals):
        line = line.strip()
        if line.startswith("{") and line.endswith("}"):
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if isinstance(event, dict) and "event" in event:
                events.append((event, at))
    if events:  # --json-stream
        for event, at in events:
            if event["event"] == "interval":
                totals = interval_totals(event["data"])
                if totals:
                    seconds, bps, retrans = totals
                    intervals.append(dict(start=at - seconds, end=at, bps=bps, retransmits=retrans))
            elif event["event"] == "end":
                end = event["data"]
    else:  # -J
        try:
            doc = json.loads("".join(lines))
        except ValueError:
            return [], None
        if not isinstance(doc, dict) or "intervals" not in doc:
            return [], None
        raw = []
        for item in doc["intervals"]:
            totals = interval_totals(item)
            if totals:
                s = item.get("sum", {})
                raw.append((s.get("start", 0), s.get("end", 0), totals[1], totals[2]))
        if raw:
            shift = end_time - raw[-1][1]
            intervals = [dict(start=a + shift, end=b + shift, bps=bps, retransmits=r)
                         for a, b, bps, r in raw]
        end = doc.get("end")
    return intervals, summary(end)


def summary(end):
    if not end:
        return None
    received = end.get("sum_received") or end.get("sum")
    sent = end.get("sum_sent") or {}
    out = {}
    if received:
        out["received_bps"] = received.get("bits_per_second")
    retrans = [x["retransmits"] for x in (sent, end.get("sum_sent_bidir_reverse") or {}) if "retransmits" in x]
    if retrans:
        out["retransmits"] = sum(retrans)
    if "sum_received_bidir_reverse" in end:
        out["received_bps"] = (out.get("received_bps") or 0) + end["sum_received_bidir_reverse"]["bits_per_second"]
    return out or None


def merge(samples, intervals):
    """Attach to each sample the iperf3 interval that overlaps it most."""
    for s in samples:
        start, end = s["t"] - s["dt"], s["t"]
        best, overlap = None, 0.0
        for i in intervals:
            o = min(end, i["end"]) - max(start, i["start"])
            if o > overlap:
                best, overlap = i, o
        if best and overlap >= s["dt"] / 2:
            s["transfer"] = dict(bps=best["bps"], retransmits=best["retransmits"])
    return samples
