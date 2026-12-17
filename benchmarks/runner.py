"""Run one prepared DUT configuration at a time, then compare matching trials."""
import argparse
import cloud
import csv
import ipaddress
import json
import os
import shutil
import signal
import socket
import statistics
import subprocess
import sys
import time
from contextlib import ExitStack, nullcontext
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"cmd/packetforge"))

from persistence import execution, publish, committed
from results import VERSION, validate, eligible
from rss import distribution
from modes import configure, rate, search
from forwarding import forward, verify
from timeline import monitor
from metrics import metrics, snapshot, telemetry
from pf_inventory import inventory, fingerprint
from pf_version import VERSION as APP_VERSION
from packetforge import attach
import pf_drops
from traffic import MATRIX, TCP, flow_count, iperf, trex

ARCH = ("linux", "xdp", "dpdk")
FIELDS = ("gbps", "wire_gbps", "mpps", "loss_pct", "latency_us", "tcp_rtt_us",
          "ram_pct_end", "cycles_per_packet", "package_watts", "gbps_per_watt")


def lab_address(value):
    ip = ipaddress.IPv4Address(value)
    if not any(ip in ipaddress.ip_network(n) for n in
               ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16","127.0.0.0/8","198.18.0.0/15")):
        raise ValueError("expected a lab IPv4 address")
    return str(ip)


def measure(args, probes, start):
    before = snapshot(args, probes)
    perf = None
    cycles = None
    with monitor(args, before, probes) as timeline:
        if args.monitoring!="minimal" and shutil.which("perf"):
            perf = subprocess.Popen(["perf", "stat", "-a", "-x,", "-e", "cycles"],
                                    stderr=subprocess.PIPE, text=True,
                                    env=dict(os.environ, LC_ALL="C"))
        try:
            timeline.summary["traffic_start_s"] = time.monotonic()-before["time"]
            traffic = start()
        finally:
            timeline.summary["traffic_stop_s"] = time.monotonic()-before["time"]
            if perf:
                perf.send_signal(signal.SIGINT)
                for line in perf.communicate()[1].splitlines():
                    fields = line.split(",")
                    if len(fields)>2 and fields[2]=="cycles" and fields[0].isdigit():
                        cycles = int(fields[0])
    return {**traffic, "hardware": timeline.summary, **metrics(before, timeline.final, traffic, cycles)}


def preflight(args, sample, tcp):
    # Isolate validation traffic from the measurement window.
    test = argparse.Namespace(**vars(args))
    test.seconds, test.pps = 2, 120
    test.mode, test.tcp_mbps = "functional", 1
    before = sample() if sample else None
    if tcp:
        result = iperf(test, "tcp-bidirectional")
    else:
        with trex(test, "bidirectional") as start:
            result = start()
    if sample:
        return verify(before, sample(), result["delivered"], True, tcp=tcp,
                      offered=result.get("offered"))
    if len(result["delivered"]) != 2 or min(result["delivered"]) <= 0:
        raise RuntimeError("dedicated lab preflight failed")
    return {"delivered": result["delivered"]}


def run(args, names):
    probes = {}
    args.monitoring = getattr(args,"monitoring","detailed")
    args.sample_interval = getattr(args,"sample_interval",1.0)
    is_cloud = bool(getattr(args, "cloud", None))
    if not is_cloud:
        args.environment = ("loopback" if args.interfaces == ["lo"] else
                            getattr(args, "environment", None) or
                            ("physical" if getattr(args, "lab", None) else "unknown"))
    with execution(args,names) as run_state, ExitStack() as stack:
        if args.arch != "dpdk":
            for dev in args.interfaces:
                socket.if_nametoindex(dev)
            if args.arch == "xdp":
                sample = stack.enter_context(forward(args.interfaces))
            elif shutil.which("ip"):
                for dev in args.interfaces:
                    status = json.loads(subprocess.check_output(["ip","-j","-d","link","show","dev",dev]))[0]
                    if args.arch == "linux" and status.get("xdp"):
                        raise ValueError(f"unexpected XDP attachment on {dev}")
            if not args.no_bpf and args.monitoring=="detailed":
                for dev in args.interfaces:
                    probes[dev] = stack.enter_context(attach(dev))
        trace_enabled = args.arch != "dpdk" and not args.no_bpf and args.monitoring=="detailed"
        args.drop_sample = stack.enter_context(pf_drops.trace(attach, trace_enabled))
        snapshot(args, probes)
        hardware = inventory()
        metadata = dict(environment=args.environment)
        if is_cloud:
            metadata.update(network_path=args.network_path, budget_mbps=args.budget_mbps,
                            configured_ceiling_mbps=args.configured_ceiling_mbps,
                            stream_mbps=args.stream_mbps)
        hardware["benchmark"] = dict(arch=args.arch, interfaces=args.interfaces, **metadata)
        if args.arch == "dpdk" and getattr(args, "socket", None):
            ports, rss = {}, {}
            telemetry(args.socket, rss, devices=ports)
            hardware["dpdk"] = dict(ports=ports, rss=rss)
        hardware["monitoring"] = dict(enabled=["cpu","ram","nic"] + ([] if args.monitoring=="minimal" else ["irq","queues","frequency"]) + (["driver","drops","temperature"] if args.monitoring=="detailed" else []),
            profile=args.monitoring,interval_s=args.sample_interval,
            socket_probes=list(probes),xdp_forwarding=args.arch=="xdp",
            drop_trace="counts" in args.drop_sample())
        hardware["fingerprint"] = fingerprint(hardware)
        inventory_file = "metadata/inventory.json"
        publish(args.output/inventory_file,hardware)
        for name in names:
            mode = getattr(args, "mode", "functional")
            tcp = name in TCP or name == cloud.UDP

            def attempt(percent, trial):
                run_args = argparse.Namespace(**vars(args))
                if percent:
                    run_args.percent = percent
                    run_args.pps = rate(name, percent)
                check = None
                if args.arch == "xdp" or mode != "functional":
                    run_state.state("preflight")
                    check = preflight(run_args, sample if args.arch == "xdp" else None, tcp)
                context = (nullcontext(lambda: iperf(run_args, name)) if tcp
                           else trex(run_args, name))
                prefix = f"{name}-{percent}pct" if percent else name
                run_args.timeline = f"{prefix}-{trial}.jsonl"
                run_args.profile = name
                run_args.loopback = tcp and not args.client and not is_cloud
                run_state.state("running")
                with context as start:
                    if args.arch == "xdp":
                        before = sample()
                    if is_cloud:
                        before = cloud.observe(args)
                    result = measure(run_args, probes, start)
                    if is_cloud:
                        result["cloud_proof"] = cloud.evidence(args, before, cloud.observe(args), result["delivered"])
                    if args.arch == "xdp":
                        proof = verify(before, sample(), result["delivered"],
                                       name in ("bidirectional", "tcp-bidirectional"),
                                       tcp=tcp, offered=result.get("offered"))
                        result["xdp_validation"] = dict(preflight=check, trial=proof)
                if name == "multiple":
                    report = distribution(result["rss"], result["nic"], result["sent"],
                                          arch=args.arch, interfaces=args.interfaces)
                    if not result["rss_stable"]:
                        report.update(status="configuration_changed", eligible=False)
                    result["queue_validation"] = report
                    print("RX distribution:", report["status"], report.get("shares_pct"))
                record = dict(fingerprint=hardware["fingerprint"],monitoring=args.monitoring,
                              schema_version=VERSION, inventory_file=inventory_file,
                              arch=args.arch, profile=name, trial=trial, seconds=args.seconds,
                              engine="iperf3" if tcp else "trex", pps=None if tcp else run_args.pps,
                              mode=mode, percent=percent, precheck=check,
                              flows=flow_count(name, getattr(args,"flows",8)),
                              tcp_mbps=(args.stream_mbps if is_cloud else args.tcp_mbps) if name in TCP else None,
                              host=socket.gethostname(), timestamp=time.time(),
                              interfaces=args.interfaces, loopback=run_args.loopback,
                              **metadata, **result)
                record = json.loads(json.dumps(record, allow_nan=False))
                validate(record)
                run_state.trial(f"{prefix}-{trial}.json",record,eligible(record))
                print(prefix, trial, round(result["gbps"], 6), "Gbps",
                      "LOAD MISSED" if result.get("load_met") is False else "", flush=True)
                return record

            if mode == "capacity":
                summary = search(name, args.percent, args.repeat, attempt)
                summary.update(inventory_file=inventory_file, arch=args.arch, seconds=args.seconds, repeat=args.repeat)
                text = json.dumps(summary, indent=2)
                run_state.inconclusive |= summary["status"]!="complete" or not summary["highest_verified"]
                publish(args.output/"capacity.json",summary)
                print(text)
            else:
                for trial in range(1, args.repeat+1):
                    attempt(getattr(args, "percent", None), trial)


def compare(paths):
    groups = {}
    fingerprints = set()
    for path in paths:
        files = sorted(path.glob("*.json"))
        if not files:
            raise ValueError(f"no samples in {path}")
        for file in files:
            if file.name in ("capacity.json","manifest.json","summary.json") or file.is_symlink():
                continue
            row = json.loads(file.read_text())
            if not committed(path,file.name,row):
                print(f"excluding incomplete run: {file}",file=sys.stderr)
                continue
            try:
                validate(row)
            except ValueError as exc:
                raise ValueError(f"{file}: {exc}") from exc
            report = row.get("queue_validation", {})
            if not eligible(row):
                print(f"excluding inconclusive sample {file}",file=sys.stderr)
                continue
            if row.get("network_path") == "direct":
                print(f"excluding direct baseline {file}", file=sys.stderr)
                continue
            if row.get("loopback") or "lo" in (row.get("interfaces") or []):
                raise ValueError("loopback smoke tests cannot be compared as forwarding results")
            fingerprints.add(row.get("fingerprint"))
            for section in ("cpu_pct", "queues", "interrupts", "nic"):
                for label, number in (row.get(section) or {}).items():
                    row[f"{section}/{label}"] = number
            key = tuple(row.get(k) for k in ("engine","profile","seconds","pps"))
            key += (row.get("mode","functional"),row.get("flows",8 if row["profile"]=="multiple" else 1),
                    row.get("tcp_mbps",10 if row["engine"]=="iperf3" else None))
            key += (report.get("rxq"), report.get("workers") or report.get("rxq"))
            key += (row.get("monitoring","legacy"),APP_VERSION)
            key += (row.get("environment","unknown"), row.get("network_path",""),
                    row.get("budget_mbps"), row.get("configured_ceiling_mbps"), row.get("stream_mbps"))
            groups.setdefault(key, {}).setdefault(row["arch"], []).append(row)
    if len(fingerprints)>1:
        print("WARNING: different hardware configuration fingerprints",file=sys.stderr)
    output = csv.writer(sys.stdout)
    output.writerow(["engine","profile","seconds","pps","mode","flows","tcp_mbps","rxq","pollers_or_rxq","monitoring","exporter_version","environment","network_path","budget_mbps","configured_ceiling_mbps","stream_mbps","metric",*ARCH])
    for key, arches in groups.items():
        detailed = sorted({k for rows in arches.values() for row in rows for k in row if "/" in k})
        for field in ("samples", *FIELDS, *detailed):
            cells = []
            for arch in ARCH:
                rows = arches.get(arch, [])
                values = [r[field] for r in rows if r.get(field) is not None]
                if field == "samples":
                    cells.append(len(rows))
                else:
                    cells.append(statistics.median(values) if values else "")
            output.writerow([*key,field,*cells])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    p = parser.add_subparsers(dest="command", required=True)
    plan = p.add_parser("plan")
    plan.add_argument("--percent", type=int, choices=range(1,101), metavar="1..100")
    p.add_parser("compare").add_argument("paths", type=Path, nargs="+")
    r = p.add_parser("run")
    r.add_argument("arch", choices=ARCH)
    r.add_argument("--interfaces", nargs="+", default=[])
    r.add_argument("--socket", default="/var/run/dpdk/rte/dpdk_telemetry.v2")
    r.add_argument("--trex", type=lab_address)
    r.add_argument("--iperf", type=lab_address)
    r.add_argument("--client", type=lab_address, help="SSH address of isolated iperf3 client")
    r.add_argument("--forward", action="store_true", help="attach the two-port XDP forwarder")
    r.add_argument("--monitoring",choices=["minimal","standard","detailed"],default="detailed")
    r.add_argument("--sample-interval",type=float,default=1.0)
    r.add_argument("--no-bpf", action="store_true")
    r.add_argument("--seconds", type=int, default=10)
    r.add_argument("--repeat", type=int, default=3)
    r.add_argument("--pps", type=int)
    r.add_argument("--mode", choices=["functional", "sustained", "capacity"], default="functional")
    r.add_argument("--cloud", type=Path, help="isolated cloud path and budget JSON")
    r.add_argument("--stream-mbps", type=int, help="cloud iperf3 target per stream and direction")
    r.add_argument("--environment", choices=["virtual-lab","physical"])
    r.add_argument("--lab", type=Path)
    r.add_argument("--percent", type=int)
    r.add_argument("--flows", type=int, default=8)
    r.add_argument("--tcp-mbps", type=int, default=10)
    r.add_argument("--output", required=True, type=Path)
    r.add_argument("--profiles", nargs="+", choices=[*MATRIX,*TCP,cloud.UDP])
    args = parser.parse_args()
    if args.command=="plan":
        if args.percent:
            print("profile,pps_per_direction,wire_gbps_per_direction")
            for name in MATRIX:
                print(f"{name},{rate(name,args.percent)},{args.percent/10}")
            return
        for name in [*MATRIX,*TCP]:
            print(name, "iperf3" if name in TCP else "TRex", *ARCH)
        return
    if args.command=="compare":
        return compare(args.paths)
    if not 0.25 <= args.sample_interval <= 10:
        parser.error("sample interval must be 0.25 to 10 seconds")
    if args.mode != "functional" and args.pps is not None:
        parser.error("--pps is functional only")
    if args.pps is None and not args.cloud:
        args.pps = 12000
    if (args.arch == "xdp") != args.forward:
        parser.error("XDP trials require explicit --forward on two isolated lab ports")
    if args.arch!="dpdk" and not args.interfaces:
        parser.error("select DUT interfaces")
    if args.iperf and ipaddress.ip_address(args.iperf).is_loopback and (
            args.arch != "linux" or args.interfaces != ["lo"] or args.client):
        parser.error("loopback testing requires linux --interfaces lo without SSH")
    names = args.profiles or (list(MATRIX) if args.trex else []) + (TCP if args.iperf else [])
    if not names or any(not (args.iperf if n in TCP or n == cloud.UDP else args.trex) for n in names):
        parser.error("provide --trex and/or --iperf for selected profiles")
    if not args.cloud and args.iperf and not args.client and not ipaddress.ip_address(args.iperf).is_loopback:
        parser.error("provide --client for an external iperf3 endpoint")
    try:
        if args.cloud:
            if args.tcp_mbps != 10:
                parser.error("use --stream-mbps for cloud tests")
            cloud.configure(args, names)
        else:
            if args.stream_mbps is not None or cloud.UDP in names or (args.lab and args.environment == "virtual-lab"):
                parser.error("cloud rates and UDP iperf require --cloud, --lab requires physical ports")
            configure(args, names)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    def interrupt(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, interrupt)
    run(args, names)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
