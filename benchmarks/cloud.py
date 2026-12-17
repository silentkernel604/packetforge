"""Bounded private iperf3 paths. No driver, routing or firewall changes."""
import ipaddress
import json
import re
import subprocess
from pathlib import Path

from traffic import TCP, flow_count

UDP = "udp-single"
PRIVATE = tuple(map(ipaddress.ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))


def private(value):
    if not isinstance(value, str) or not any(ipaddress.IPv4Address(value) in n for n in PRIVATE):
        raise ValueError("cloud endpoints must be private IPv4 addresses")
    return value


def budget(rate, profile, limit, ceiling):
    factor = 2 if profile == "tcp-bidirectional" else flow_count(profile)
    return (type(rate) is int and type(limit) is int and 1 <= rate * factor <= limit <= 10000
            and (ceiling is None or type(ceiling) is int and limit <= ceiling <= 1000000))


def configure(args, names):
    cfg = json.loads(args.cloud.read_text())
    if not isinstance(cfg, dict) or cfg.get("isolated") is not True:
        raise ValueError("explicit isolated cloud lab required")
    path = cfg.get("path")
    routed = path == "routed"
    if (path not in ("direct", "routed") or args.arch != "linux" or args.mode != "functional"
            or args.lab or args.trex or args.percent is not None or args.pps is not None
            or args.flows != 8 or args.environment or len(names) != 1
            or names[0] not in [*TCP, UDP] or not 1 <= args.seconds <= 60 or not 1 <= args.repeat <= 10):
        raise ValueError("cloud requires one functional Linux iperf3 profile, 1..60s and 1..10 trials")
    devices = args.interfaces
    if (devices != cfg.get("interfaces") or len(devices) != 1 + routed or len(set(devices)) != len(devices)
            or any(d == "lo" or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,14}", d) for d in devices)):
        raise ValueError("select configured cloud test devices in order")
    args.source = private(cfg.get("source"))
    if (private(args.iperf) != cfg.get("server") or args.source == args.iperf
            or args.client != cfg.get("client") or bool(args.client) != routed
            or routed and private(args.client) in (args.source, args.iperf)):
        raise ValueError("cloud endpoint mismatch")
    args.network_path = path
    args.budget_mbps = cfg.get("budget_mbps")
    args.configured_ceiling_mbps = cfg.get("configured_ceiling_mbps")
    if not budget(args.stream_mbps, names[0], args.budget_mbps, args.configured_ceiling_mbps):
        raise ValueError("explicit --stream-mbps must fit aggregate cloud budget and configured ceiling")
    args.environment = "cloud-vm"


def route(*spec):
    rows = json.loads(subprocess.check_output(["ip", "-j", "route", "get", *spec], timeout=5))
    if len(rows) != 1 or rows[0].get("type", "unicast") != "unicast":
        raise ValueError("expected one non-local route")
    return rows[0]["dev"]


def observe(args):
    """Check both FIB lookups and independent guest counters around each interval."""
    src, dst = args.source, args.iperf
    if args.network_path == "direct":
        devices = [route(dst, "from", src)]
    else:
        left, right = args.interfaces
        if Path("/proc/sys/net/ipv4/ip_forward").read_text().strip() != "1":
            raise ValueError("DUT IPv4 forwarding disabled")
        devices = [route(src, "from", dst, "iif", right), route(dst, "from", src, "iif", left)]
    if devices != args.interfaces:
        raise ValueError("cloud path differs from test devices")
    return [int((Path("/sys/class/net") / dev / "statistics" / key).read_text())
            for dev in devices for key in ("rx_bytes", "tx_bytes")]


def evidence(args, before, after, delivered):
    delta = [b-a for a, b in zip(before, after)]
    if not delivered or min(delivered) <= 0 or min(delta) <= 0:
        raise ValueError("missing end-to-end or reverse traffic")
    # Client TX or DUT ingress and egress must cover application bytes.
    if (len(delta) == 2 and (delta[1] < delivered[0] or len(delivered) == 2 and delta[0] < delivered[1]) or
            len(delta) == 4 and (min(delta[0], delta[3]) < delivered[0] or
                len(delivered) == 2 and min(delta[1], delta[2]) < delivered[1])):
        raise ValueError("insufficient device traffic for delivery")
    return dict(devices=args.interfaces, byte_deltas=delta, source=args.source, server=args.iperf)


def validate(row):
    env = row.get("environment", "loopback" if row.get("loopback") else "unknown")
    if (env == "loopback") != bool(row.get("loopback")):
        raise ValueError("inconsistent environment")
    if env != "cloud-vm":
        if (env not in ("physical", "virtual-lab", "loopback", "unknown") or
                any(k in row for k in ("network_path", "budget_mbps", "configured_ceiling_mbps",
                                       "stream_mbps", "cloud_proof")) or row.get("profile") == UDP):
            raise ValueError("invalid environment metadata")
        return
    p = row.get("cloud_proof")
    path = row.get("network_path")
    devices = row.get("interfaces")
    rate = row.get("stream_mbps")
    if (row.get("arch") != "linux" or row.get("engine") != "iperf3" or row.get("mode") != "functional"
            or path not in ("direct", "routed") or not isinstance(p, dict)
            or not isinstance(devices, list) or len(devices) != 1 + (path == "routed")
            or devices != p.get("devices") or len(set(devices)) != len(devices) or not all(devices)
            or private(p.get("source")) == private(p.get("server"))
            or not budget(rate, row.get("profile"), row.get("budget_mbps"), row.get("configured_ceiling_mbps"))
            or row.get("profile") != UDP and row.get("tcp_mbps") != rate
            or type(row.get("seconds")) is not int or row["seconds"] > 60):
        raise ValueError("invalid cloud path or budget")
    from forwarding import counts
    from types import SimpleNamespace
    delta = p.get("byte_deltas")
    if not counts(delta, len(devices)*2) or not counts(row.get("delivered"), 2 if row.get("profile") == "tcp-bidirectional" else 1):
        raise ValueError("missing cloud delivery counters")
    evidence(SimpleNamespace(interfaces=devices, source=p["source"], iperf=p["server"]),
             [0]*len(delta), delta, row["delivered"])
