"""Read counters on the machine under test."""
import json
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"cmd/packetforge"))
import pf_drops


def read(path):
    try:
        return Path(path).read_text()
    except OSError:
        return ""


def telemetry(path, rss=None, devices=None):
    # DPDK telemetry v2 uses a greeting and one JSON reply per datagram.
    with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as s:
        s.settimeout(2)
        s.connect(path)
        hello = json.loads(s.recv(65536))

        def query(command):
            s.sendall(command.encode())
            reply = json.loads(s.recv(hello["max_output_len"]))
            return reply[command.split(",")[0]]

        ports = query("/ethdev/list")
        if len(ports) != 2:
            raise ValueError("expected two DPDK ports")
        counters = {}
        commands = query("/") if rss is not None or devices is not None else []
        has_rss = rss is not None and "/packetforge/rss" in commands
        for port in ports:
            if has_rss:
                info = query(f"/packetforge/rss,{port}") or {}
                for k in list(info):
                    if k.startswith("rx_q"):
                        counters[f"{port}/polled/{k}"] = info.pop(k)
                rss[str(port)] = info
            if devices is not None:
                device = devices[str(port)] = {}
                for op in ("info", "link_status"):
                    if f"/ethdev/{op}" in commands:
                        data = query(f"/ethdev/{op},{port}") or {}
                        if isinstance(data, dict):
                            device[op] = {k:v for k,v in data.items() if k.lower() in (
                                "name", "driver_name", "driver", "port_id", "numa_node", "socket_id",
                                "nb_rx_queues", "nb_tx_queues", "speed", "status", "duplex", "mtu",
                                "rx_offloads", "tx_offloads", "firmware_version", "autoneg")}
            for op in ("stats", "xstats"):
                values = query(f"/ethdev/{op},{port}")
                if not values and op == "stats":
                    raise ValueError("DPDK statistics unavailable")
                for key, value in (values or {}).items():
                    if isinstance(value, list):
                        for i, n in enumerate(value):
                            counters[f"{port}/{op}/{key}_{i}"] = n
                    elif isinstance(value, int):
                        counters[f"{port}/{op}/{key}"] = value
        return counters


def linux(interfaces, rss, periodic=False):
    counters = {}
    for dev in interfaces:
        base = Path("/sys/class/net") / dev / "statistics"
        for key in ("rx_packets", "tx_packets", "rx_bytes", "tx_bytes", "rx_dropped", "tx_dropped"):
            counters[f"{dev}/{key}"] = int((base / key).read_text())
        missed = read(base/"rx_missed_errors").strip()
        if missed.isdecimal():
            counters[f"{dev}/rx_missed_errors"] = int(missed)
        rss[dev] = {"rxq":len(list((base.parent/"queues").glob("rx-*")))}
        if shutil.which("ethtool"):
            if not periodic:
                fields = subprocess.run(["ethtool","-n",dev,"rx-flow-hash","udp4"],
                                        capture_output=True, text=True, timeout=5)
                rss[dev]["udp4_fields"] = fields.stdout.strip() if fields.returncode == 0 else None
            result = subprocess.run(["ethtool", "-S", dev], capture_output=True, text=True, timeout=5)
            for key, n in re.findall(r"^\s*([^:\n]+):\s*(\d+)$", result.stdout, re.M):
                counters[f"{dev}/driver/{key}"] = int(n)
    return counters


def snapshot(args, probes, periodic=False):
    rss = {}
    nic = telemetry(args.socket, rss) if args.arch == "dpdk" else linux(args.interfaces, rss, periodic)
    cpu = {}
    for line in read("/proc/stat").splitlines():
        if re.match(r"cpu\d+ ", line):
            key, *ticks = line.split()
            ticks = list(map(int, ticks[:8]))
            cpu[key] = (sum(ticks), ticks[3]+ticks[4])
    mem = dict(re.findall(r"^(MemTotal|MemAvailable):\s+(\d+)", read("/proc/meminfo"), re.M))
    irq = {}
    lines = read("/proc/interrupts").splitlines()
    if lines:
        for line in lines[1:]:
            fields = line.split()
            if fields and fields[0].rstrip(":").isdigit():
                for core, n in zip(lines[0].split(), fields[1:]):
                    if n.isdigit():
                        irq[f"{fields[0]}{fields[-1]}/{core}"] = int(n)
    power = {}
    for p in Path("/sys/class/powercap").glob("*rapl:*"):
        if read(p/"name").startswith("package-"):
            energy = read(p/"energy_uj").strip()
            limit = read(p/"max_energy_range_uj").strip()
            if energy.isdigit() and limit.isdigit():
                power[p.name] = (int(energy), int(limit))
    trace = getattr(args, "drop_sample", lambda: {"unavailable": "tracing disabled"})
    return dict(cpu=cpu, rss=rss, ram=100*(1-int(mem["MemAvailable"])/int(mem["MemTotal"])),
                irq=irq, power=power, nic=nic, time=time.monotonic(),
                dpdk=args.arch=="dpdk", drops=pf_drops.host_snapshot(trace),
                ebpf={name: fn() for name, fn in probes.items()})


def difference(a, b):
    return {k: v-a[k] for k, v in b.items() if k in a and v >= a[k]}


def interval(a, b):
    cpu = {}
    for key, (total, idle) in b["cpu"].items():
        if key in a["cpu"]:
            dt = total-a["cpu"][key][0]
            if dt > 0:
                cpu[key] = 100*(1-(idle-a["cpu"][key][1])/dt)
    duration = b["time"]-a["time"]
    nic = difference(a["nic"], b["nic"])
    queues = {k: v for k, v in nic.items()
              if re.search(r"queue|q_[io]packets|(?:rx|tx)[_-]?q?[_-]?\d+", k, re.I)}
    drops = (pf_drops.report(a["drops"], b["drops"], nic, b["dpdk"])
             if "drops" in a and "drops" in b else None)
    return dict(drop_analysis=drops, window_s=duration, cpu_pct=cpu, ram_pct_end=b["ram"],
                interrupts=difference(a["irq"], b["irq"]) or None,
                nic=nic, queues=queues or None)


def metrics(a, b, traffic, cycles):
    window = interval(a, b)
    duration = window["window_s"]
    watts = None
    if a["power"] and a["power"].keys() == b["power"].keys():
        joules = sum((n-a["power"][k][0]) % limit for k, (n, limit) in b["power"].items()) / 1e6
        watts = joules/duration if joules else None
    ebpf = {}
    for dev, values in b["ebpf"].items():
        diff = [y-x for x, y in zip(a["ebpf"][dev], values)]
        ebpf[dev] = dict(zip(("tcp","udp","icmp","other"),
                             [sum(diff[i::10]) for i in range(4)]))
    packets = traffic.get("received")
    return dict(rss=b.get("rss", {}), rss_stable=a.get("rss")==b.get("rss"),
                **window, ebpf=ebpf or None,
                cycles_per_packet=cycles/packets if cycles and packets else None,
                package_watts=watts, gbps_per_watt=traffic["gbps"]/watts if watts else None)
