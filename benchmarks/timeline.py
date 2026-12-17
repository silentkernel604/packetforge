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
        self.summary = dict(file=args.timeline, samples=0,
                            missed=0, peak_cpu_pct={}, peak_ram_pct=first["ram"])

    def record(self, current, live=True):
        values = interval(self.previous, current)
        row = dict(run_id=self.run_id, arch=self.args.arch, profile=self.args.profile,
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
        report["peak_ram_pct"] = max(report["peak_ram_pct"], current["ram"])
        # A few scheduler ticks in the final tail can distort the CPU peak.
        if values["window_s"] < 0.5:
            return
        peaks = report["peak_cpu_pct"]
        for core, value in values["cpu_pct"].items():
            peaks[core] = max(peaks.get(core, 0), value)

    def poll(self, stop):
        deadline = self.origin + 1
        while not stop.wait(max(0, deadline-time.monotonic())):
            try:
                current = snapshot(self.args, {}, periodic=True)
                if stop.is_set():
                    return
                self.record(current)
            except Exception as exc:
                self.summary["last_error"] = str(exc)
                self.summary["missed"] += 1
            deadline += 1
            while deadline <= time.monotonic():
                self.summary["missed"] += 1
                deadline += 1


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
        timeline.final = snapshot(args, probes)
        timeline.record(timeline.final, live=False)
