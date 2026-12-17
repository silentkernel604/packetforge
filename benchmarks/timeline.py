"""Stream interval counters separately from completed benchmark results."""
import json
import threading
import time
import uuid
from contextlib import contextmanager

from metrics import interval, snapshot


class Timeline:
    def __init__(self, args, first, stream):
        self.args = args
        self.previous = first
        self.origin = first["time"]
        self.run_id = uuid.uuid4().hex
        self.stream = stream
        self.live = args.output / "hardware.live"
        self.period = getattr(args,"sample_interval",1.0)
        self.summary = dict(file=args.timeline, samples=0, requested_s=self.period,
                            profile=getattr(args,"monitoring","detailed"), errors=[],
                            collection_s=first.get("collection_s",0),available={},
                            missed=0, peak_cpu_pct={}, peak_ram_pct=first["ram"])

    def record(self, current, live=True):
        values = interval(self.previous, current)
        row = dict(requested_s=self.period,run_id=self.run_id, arch=self.args.arch, profile=self.args.profile,
                   environment=getattr(self.args,"environment","unknown"), network_path=getattr(self.args,"network_path",None),
                   loopback=self.args.loopback, timestamp=time.time(),
                   elapsed_s=current["time"]-self.origin, **values)
        data = json.dumps(row, separators=(",", ":"))
        self.stream.write(data + "\n")
        self.stream.flush()
        if live:
            tmp = self.live.with_suffix(".tmp")
            tmp.write_text(data)
            tmp.replace(self.live)
        self.previous = current
        report = self.summary
        report["samples"] += 1
        report["collection_s"] += current.get("collection_s",0)
        report["errors"].extend(values["errors"])
        report["last_window_s"] = values["window_s"]
        report["elapsed_s"] = row["elapsed_s"]
        for key in ("cpu_pct","ram_pct_end","nic","interrupts","queues","drop_analysis","frequency_mhz","temperature_c"):
            report["available"][key] = values.get(key) is not None
        if current["ram"] is not None:
            report["peak_ram_pct"] = max(report["peak_ram_pct"] or 0,current["ram"])
        # A few scheduler ticks in the final tail can distort the CPU peak.
        if values["window_s"] < self.period/2:
            return
        peaks = report["peak_cpu_pct"]
        for core, value in values["cpu_pct"].items():
            peaks[core] = max(peaks.get(core, 0), value)

    def poll(self, stop):
        deadline = self.origin + self.period
        while not stop.wait(max(0, deadline-time.monotonic())):
            try:
                current = snapshot(self.args, {}, periodic=True)
                if stop.is_set():
                    return
                self.record(current)
            except Exception as exc:
                self.summary["errors"].append(type(exc).__name__)
                self.summary["missed"] += 1
            deadline += self.period
            while deadline <= time.monotonic():
                self.summary["missed"] += 1
                deadline += self.period


@contextmanager
def monitor(args, first, probes):
    stop = threading.Event()
    with (args.output / args.timeline).open("x") as stream:
        timeline = Timeline(args, first, stream)
        worker = threading.Thread(target=timeline.poll, args=(stop,))
        worker.start()
        try:
            yield timeline
        finally:
            stop.set()
            worker.join()
            timeline.live.unlink(missing_ok=True)
            timeline.live.with_suffix(".tmp").unlink(missing_ok=True)
        timeline.final = snapshot(args, probes)
        timeline.record(timeline.final, live=False)
