"""Dedicated lab constraints and integer-percent capacity search."""
import json
import re
from statistics import median

from traffic import MATRIX, TCP


def rate(profile, percent):
    """Whole frames/s per direction at a percentage of 10 GbE."""
    mix = MATRIX[profile]
    return (100_000_000 * percent * sum(w for _, w in mix)
            // (8 * sum((size + 20)*w for size, w in mix)))


def configure(args, names):
    if len(set(names)) != len(names):
        raise ValueError("duplicate profiles")
    if args.mode == "functional":
        if (args.lab or args.percent is not None or args.flows != 8 or args.tcp_mbps != 10
                or not 1 <= args.seconds <= 60 or not 1 <= args.repeat <= 10
                or not 120 <= args.pps <= 12000):
            raise ValueError("functional limits: 1..60s, 1..10 trials, 120..12000 pps, 8 flows, 10 Mbps")
        return
    if not args.lab or not args.profiles or args.pps != 12000:
        raise ValueError("explicit --lab and --profiles required, omit --pps")
    if len(names) != 1:
        raise ValueError("select one lab profile per run")
    if not 5 <= args.seconds <= 300 or not 1 <= args.repeat <= 20 or not 2 <= args.flows <= 64:
        raise ValueError("lab limits: 5..300s, 1..20 trials, 2..64 flows")
    lab = json.loads(args.lab.read_text())
    if lab.get("isolated") is not True or lab.get("line_gbps") != 10:
        raise ValueError("requires an isolated 10 GbE lab")
    ceiling = lab.get("max_percent")
    if type(ceiling) is not int or not 1 <= ceiling <= 100:
        raise ValueError("max_percent must be 1..100")
    if names[0] != "multiple" and args.flows != 8:
        raise ValueError("--flows applies only to multiple")
    if names[0] not in TCP and args.tcp_mbps != 10:
        raise ValueError("--tcp-mbps applies only to TCP")
    if args.arch != "dpdk" and (len(set(args.interfaces)) != 2 or lab.get("interfaces") != args.interfaces
                               or len(args.interfaces) != 2 or "lo" in args.interfaces):
        raise ValueError("select the configured pair of lab interfaces")
    if args.arch == "dpdk" and args.socket != lab.get("socket"):
        raise ValueError("DPDK socket differs from lab manifest")
    if args.mode == "capacity":
        if args.percent is not None or args.repeat < 2 or not args.trex:
            raise ValueError("capacity requires TRex, at least two repeats and no --percent")
        args.percent = ceiling
    elif args.trex and (args.percent is None or not 1 <= args.percent <= ceiling):
        raise ValueError("sustained TRex requires --percent within lab ceiling")
    if names[0] in TCP:
        if (args.mode != "sustained" or args.trex or not args.client or args.percent is not None
                or args.client != lab.get("client") or args.iperf != lab.get("iperf")
                or args.client == args.iperf):
            raise ValueError("TCP requires sustained mode and configured client/server pair")
        streams = 4 if names[0] == "tcp-multiple" else 1
        if not 1 <= streams*args.tcp_mbps <= ceiling*100:
            raise ValueError("TCP aggregate exceeds lab budget or is zero")
    else:
        macs = lab.get("macs", [])
        if (args.iperf or lab.get("trex") != args.trex or len(macs) != 2
                or len(set(macs)) != 2 or not all(re.fullmatch(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}", m) for m in macs)):
            raise ValueError("configure dedicated TRex server and two distinct lowercase port MACs")
        args.macs = macs
    if args.seconds * args.repeat * (8 if args.mode == "capacity" else 1) > 3600:
        raise ValueError("planned traffic exceeds one hour per run")


def search(name, ceiling, repeat, trial):
    """Find the highest tested zero-loss step. Never infer DUT loss from underdrive."""
    low, high = 0, ceiling
    best = None
    steps = []
    status = "complete"
    while low < high:
        pct = (low+high+1)//2
        rows = [trial(pct, i+1) for i in range(repeat)]
        if name == "multiple" and not all(r.get("queue_validation", {}).get("eligible") for r in rows):
            status = "inconclusive_queues"
            steps.append([pct, status])
            break
        if not all(r["load_met"] for r in rows):
            status = "inconclusive_load"
            steps.append([pct, status])
            break
        if all(r["received"] == r["sent"] for r in rows):
            low = pct
            best = dict(percent=pct, requested_pps_per_direction=rate(name, pct),
                        wire_gbps=median(r["wire_gbps"] for r in rows),
                        mpps=median(r["mpps"] for r in rows))
            steps.append([pct, "pass"])
        else:
            high = pct-1
            steps.append([pct, "loss"])
    return dict(profile=name, status=status, ceiling_percent=ceiling,
                highest_verified=best, steps=steps)
