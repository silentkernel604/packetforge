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


def telemetry(path, rss=None, devices=None, level="detailed"):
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
        has_rss = level!="minimal" and rss is not None and "/packetforge/rss" in commands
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
            for op in (("stats","xstats") if level=="detailed" else ("stats",)):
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


def linux(interfaces, rss, periodic=False, profile="detailed", errors=None):
    counters = {}
    for dev in interfaces:
        base = Path("/sys/class/net") / dev / "statistics"
        for key in ("rx_packets", "tx_packets", "rx_bytes", "tx_bytes", "rx_dropped", "tx_dropped", "rx_errors", "tx_errors"):
            counters[f"{dev}/{key}"] = int((base / key).read_text())
        missed = read(base/"rx_missed_errors").strip()
        if missed.isdecimal():
            counters[f"{dev}/rx_missed_errors"] = int(missed)
        rss[dev] = {"rxq":len(list((base.parent/"queues").glob("rx-*")))}
        if profile=="minimal" or not shutil.which("ethtool"):
            continue
        try:
            if not periodic:
                fields = subprocess.run(["ethtool","-n",dev,"rx-flow-hash","udp4"],
                                        capture_output=True, text=True, timeout=5)
                rss[dev]["udp4_fields"] = fields.stdout.strip() if fields.returncode == 0 else None
            result = subprocess.run(["ethtool", "-S", dev], capture_output=True, text=True, timeout=5)
            for key, n in re.findall(r"^\s*([^:\n]+):\s*(\d+)$", result.stdout, re.M):
                if profile=="detailed" or re.search(r"queue|(?:rx|tx)[_-]?q?[_-]?\d+",key,re.I):
                    counters[f"{dev}/driver/{key}"] = int(n)
            if result.returncode and errors is not None:
                errors.append(dev+" driver statistics unavailable")
        except (OSError,subprocess.TimeoutExpired) as exc:
            if errors is not None:
                errors.append(dev+" ethtool "+type(exc).__name__)
    return counters


def snapshot(args, probes, periodic=False):
    start = time.monotonic()
    rss, errors = {}, []
    profile = getattr(args,"monitoring","detailed")
    # Keep mandatory queue evidence at trial boundaries even with minimal polling.
    level = "standard" if profile=="minimal" and not periodic and getattr(args,"profile","")=="multiple" else profile
    if args.arch == "dpdk":
        nic = telemetry(args.socket,rss,level=level)
    else:
        nic = linux(args.interfaces,rss,periodic,level,errors)
    irq_ticks, freq, temperature = {}, {}, {}

    cpu = {}
    for line in read("/proc/stat").splitlines():
        if re.match(r"cpu\d+ ", line):
            key, *ticks = line.split()
            ticks = list(map(int, ticks[:8]))
            cpu[key] = (sum(ticks), ticks[3]+ticks[4])
            if profile!="minimal":
                irq_ticks[key] = ticks[5:7]
                value = read(f"/sys/devices/system/cpu/{key}/cpufreq/scaling_cur_freq").strip()
                if value.isdigit():
                    freq[key] = int(value)/1000
    if profile=="detailed":
        for sensor in Path("/sys/class/hwmon").glob("hwmon*"):
            if read(sensor/"name").strip() in ("coretemp","k10temp","cpu_thermal","zenpower"):
                for path in sensor.glob("temp*_input"):
                    value = read(path).strip()
                    if value.lstrip("-").isdigit():
                        temperature[sensor.name+"/"+path.name] = int(value)/1000
    mem = dict(re.findall(r"^(MemTotal|MemAvailable):\s+(\d+)", read("/proc/meminfo"), re.M))
    irq = {}
    lines = read("/proc/interrupts").splitlines() if profile!="minimal" else []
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
    ram = 100*(1-int(mem["MemAvailable"])/int(mem["MemTotal"])) if mem.get("MemAvailable") and int(mem.get("MemTotal",0)) else None
    drops = pf_drops.host_snapshot(trace) if profile=="detailed" else None
    ebpf = {name:fn() for name,fn in probes.items()}
    now = time.monotonic()
    return dict(cpu=cpu, rss=rss, ram=ram, irq_ticks=irq_ticks, frequency_mhz=freq or None,
                temperature_c=temperature or None, collection_s=now-start, errors=errors,
                irq=irq, power=power, nic=nic, time=now,
                dpdk=args.arch=="dpdk", drops=drops, ebpf=ebpf)


def difference(a, b):
    return {k: v-a[k] for k, v in b.items() if k in a and v >= a[k]}


def interval(a, b):
    cpu, hard, soft = {}, {}, {}
    for key, (total, idle) in b["cpu"].items():
        if key in a["cpu"]:
            dt = total-a["cpu"][key][0]
            idle_change = idle-a["cpu"][key][1]
            if dt > 0 and 0 <= idle_change <= dt:
                cpu[key] = 100*(1-idle_change/dt)
                if key in a.get("irq_ticks",{}) and key in b.get("irq_ticks",{}):
                    for i,target in enumerate((hard,soft)):
                        ticks = b["irq_ticks"][key][i]-a["irq_ticks"][key][i]
                        if 0<=ticks<=dt:
                            target[key] = 100*ticks/dt
    duration = b["time"]-a["time"]
    if duration<=0:
        raise ValueError("empty monitoring interval")
    nic = difference(a["nic"], b["nic"])
    queues = {k: v for k, v in nic.items()
              if re.search(r"queue|q_[io]packets|(?:rx|tx)[_-]?q?[_-]?\d+", k, re.I)}
    drops = (pf_drops.report(a["drops"], b["drops"], nic, b["dpdk"])
             if a.get("drops") and b.get("drops") else None)
    rates = {k:v/duration for k,v in nic.items() if re.search(
        r"/(?:[rt]x_(?:packets|bytes|errors|dropped|missed_errors)|stats/(?:[io](?:packets|bytes|errors)|imissed))$",k)}
    queue_rates, by_device = {}, {}
    for k,v in queues.items():
        if re.fullmatch(r"[^/]+/(?:driver|polled)/rx[_-]?(?:queue[_-]?|q)?\d+[_-]packets",k,re.I):
            queue_rates[k] = v/duration
            by_device.setdefault(k.split("/")[0],[]).append(v)
    imbalance = {k:max(v)*len(v)/sum(v) for k,v in by_device.items() if sum(v)}
    return dict(drop_analysis=drops, irq_pct=hard or None,softirq_pct=soft or None,
                frequency_mhz=b.get("frequency_mhz"),temperature_c=b.get("temperature_c"),
                collection_s=b.get("collection_s"),errors=b.get("errors",[]),
                resets=[k for k,v in b["nic"].items() if k in a["nic"] and v<a["nic"][k]],
                nic_per_s=rates,queue_pps=queue_rates or None,queue_max_over_mean=imbalance or None, window_s=duration, cpu_pct=cpu, ram_pct_end=b["ram"],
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
