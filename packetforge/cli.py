"""packetforge inspect | doctor | watch | run | report"""
import argparse
import datetime
import json
import math
import subprocess
import sys
import threading
import time
from contextlib import ExitStack
from pathlib import Path

from . import __version__, counters, drops, iperf, report
from .interval import sample


def start_tracer(stack, enabled):
    """The drop-reason reader, or None with a note on stderr."""
    if not enabled:
        return None
    try:
        return stack.enter_context(drops.tracer())
    except OSError as exc:
        print(f"packetforge: kernel drop reasons off: {exc}", file=sys.stderr)
        return None


def sampler(ifaces, tracer, interval, origin, stop=None):
    """Yields a sample every interval seconds, on a fixed schedule. When
    stop() turns true, yields one last, shorter sample and ends."""
    previous = counters.snapshot(ifaces, tracer)
    deadline = previous["time"] + interval
    while True:
        stopped = False
        while time.monotonic() < deadline:
            if stop and stop():
                stopped = True
                break
            time.sleep(min(0.05, max(0, deadline - time.monotonic())))
        current = counters.snapshot(ifaces, tracer)
        if not stopped or current["time"] - previous["time"] >= 0.2 * interval:
            yield sample(previous, current, origin)
        if stopped:
            return
        previous = current
        deadline += interval
        while deadline <= time.monotonic():  # fell behind; skip ahead
            deadline += interval


def cmd_watch(args):
    with ExitStack() as stack:
        tracer = start_tracer(stack, not args.no_trace)
        origin = time.monotonic()
        for n, s in enumerate(sampler(args.interface, tracer, args.interval, origin), 1):
            if args.json:
                print(json.dumps(s), flush=True)
            else:
                clear = "\033[H\033[2J" if sys.stdout.isatty() and args.count != 1 else ""
                print(clear + report.screen(s), flush=True)
            if args.count and n >= args.count:
                return 0


def cmd_run(args):
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        sys.exit("packetforge run: give the transfer command after --, for example:\n"
                 "  packetforge run -i eth0 -- iperf3 -c 10.0.2.10 -P 4 -t 30 --json-stream")
    from .inventory import inventory
    output = args.output or Path(datetime.datetime.now().strftime("packetforge-%Y%m%d-%H%M%S.json"))
    record = dict(packetforge=__version__, command=command, interfaces=args.interface,
                  interval=args.interval, inventory=inventory())
    samples, lines, arrivals = [], [], []
    with ExitStack() as stack:
        tracer = start_tracer(stack, not args.no_trace)
        origin = time.monotonic()
        proc = subprocess.Popen(command, stdout=subprocess.PIPE, text=True, bufsize=1)

        def read_output():
            echo = None  # pass plain-text output through; keep JSON to ourselves
            for line in proc.stdout:
                lines.append(line)
                arrivals.append(time.monotonic() - origin)
                if echo is None and line.strip():
                    echo = not line.lstrip().startswith("{")
                if echo:
                    sys.stderr.write(line)
        reader = threading.Thread(target=read_output, daemon=True)
        reader.start()
        print(report.header(args.interface), flush=True)
        try:
            for s in sampler(args.interface, tracer, args.interval, origin,
                             stop=lambda: proc.poll() is not None):
                n = len(lines)
                if n and lines[0].startswith('{"event"'):  # iperf3 --json-stream
                    iperf.merge([s], iperf.parse(lines[:n], arrivals[:n], s["t"])[0])
                samples.append(s)
                print(report.line(s), flush=True)
        except KeyboardInterrupt:
            proc.terminate()
        proc.wait()
        reader.join(timeout=5)
    # iperf3 -J prints its results as the test ends: anchor its intervals there.
    end = arrivals[-1] if arrivals else time.monotonic() - origin
    intervals, transfer = iperf.parse(lines, arrivals, end)
    streamed = any(s.get("transfer") for s in samples)
    iperf.merge(samples, intervals)
    if intervals and not streamed:
        print("\nWith iperf3's per-second results:\n" + report.header(args.interface))
        for s in samples:
            print(report.line(s))
    elif not intervals:
        print("\n(no iperf3 JSON in the command's output: add --json-stream or -J to iperf3 "
              "to see goodput and retransmits per second)")
    record.update(exit_code=proc.returncode, transfer=transfer, samples=samples)
    output.write_text(json.dumps(record, indent=1) + "\n")
    print(report.summary(samples, transfer))
    print(f"\nSaved {output}")
    return proc.returncode


def cmd_report(args):
    record = json.loads(args.file.read_text())
    samples = record["samples"]
    print(f"{' '.join(record['command'])}\n")
    print(report.header(record["interfaces"]))
    for s in samples:
        print(report.line(s))
    print(report.summary(samples, record.get("transfer")))
    return 0


def cmd_inspect(args):
    from .inventory import inventory
    text = json.dumps(inventory(), indent=2)
    if args.output:
        args.output.write_text(text + "\n")
    else:
        print(text)
    return 0


def cmd_doctor(args):
    from .doctor import doctor
    return doctor()


def parse_args(argv=None):
    cli = argparse.ArgumentParser(prog="packetforge", description="Run a transfer through a Linux box "
                                  "and see, second by second, where its throughput is lost.")
    cli.add_argument("--version", action="version", version=f"packetforge {__version__}")
    sub = cli.add_subparsers(dest="cmd", required=True)

    def sampling(p):
        p.add_argument("-i", "--interface", action="append", required=True,
                       help="interface to watch; repeat for each (e.g. the firewall's inside and outside)")
        p.add_argument("--interval", type=float, default=1.0, help="seconds per sample (default 1)")
        p.add_argument("--no-trace", action="store_true", help="don't trace kernel drop reasons")

    p = sub.add_parser("watch", help="live view: interfaces, queues, cores and drops each second")
    sampling(p)
    p.add_argument("--json", action="store_true", help="print one JSON sample per line")
    p.add_argument("--count", type=int, help="stop after this many samples")
    p.set_defaults(fn=cmd_watch)

    p = sub.add_parser("run", help="run a transfer command and record every second of it",
                       usage="packetforge run -i IFACE [-i IFACE] [-o FILE] -- COMMAND ...")
    sampling(p)
    p.add_argument("-o", "--output", type=Path, help="where to save the run (default packetforge-DATE.json)")
    p.add_argument("command", nargs=argparse.REMAINDER, help="the transfer, e.g. iperf3 -c HOST --json-stream")
    p.set_defaults(fn=cmd_run)

    p = sub.add_parser("report", help="show a saved run again")
    p.add_argument("file", type=Path)
    p.set_defaults(fn=cmd_report)

    p = sub.add_parser("inspect", help="CPUs, NICs, queues, IRQ affinity and network sysctls, as JSON")
    p.add_argument("-o", "--output", type=Path)
    p.set_defaults(fn=cmd_inspect)

    p = sub.add_parser("doctor", help="check what PacketForge can see on this machine")
    p.set_defaults(fn=cmd_doctor)

    args = cli.parse_args(argv)
    if hasattr(args, "interval") and (not math.isfinite(args.interval) or args.interval < 0.2):
        cli.error("--interval must be at least 0.2 seconds")
    return args


def main(argv=None):
    args = parse_args(argv)
    try:
        sys.exit(args.fn(args) or 0)
    except KeyboardInterrupt:
        sys.exit(130)
    except OSError as exc:
        sys.exit(f"packetforge: {exc}")
