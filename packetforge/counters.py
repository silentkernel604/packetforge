"""Read the counters that show where a Linux box loses throughput.

A snapshot is a plain dict of cumulative counters. interval.py turns two
snapshots into rates and changes. Parsers take text so tests can feed them
fixtures.
"""
import re
import subprocess
import time
from pathlib import Path

PROC = Path("/proc")
SYS_NET = Path("/sys/class/net")

# Interface counters from sysfs that mean a packet was lost.
DEVICE_DROPS = ("rx_dropped", "tx_dropped", "rx_missed_errors", "rx_fifo_errors",
                "rx_over_errors", "tx_fifo_errors", "tx_aborted_errors")

# ethtool -S names that count losses. Cloud NICs report their own shaping
# here (ENA: bw_in_allowance_exceeded, pps_allowance_exceeded, ...).
DROP_NAME = re.compile(r"drop|discard|miss|no_?buf|out_of_buffer|fifo|over_mru|alloc_?fail|full|"
                       r"allowance_exceeded|timeout", re.I)

# Per-queue ethtool names, by driver family. Each yields direction, queue
# and the rest of the name.
QUEUE_NAMES = (
    # virtio_net, ixgbe, igb, ice: rx_queue_0_packets; mlx5: rx0_packets;
    # i40e: rx-0.packets
    re.compile(r"^(?P<dir>rx|tx)[_-]?(?:queue[_-]?)?(?P<q>\d+)[_.](?P<metric>\w+)$"),
    # ena: queue_0_rx_cnt
    re.compile(r"^queue_(?P<q>\d+)_(?P<dir>rx|tx)_(?P<metric>\w+)$"),
    # gve (GCP gVNIC): rx_bytes[0]
    re.compile(r"^(?P<dir>rx|tx)_(?P<metric>\w+)\[(?P<q>\d+)\]$"),
    # bnxt: [0]: rx_ucast_packets
    re.compile(r"^\[(?P<q>\d+)\]: (?P<dir>rx|tx)_(?P<metric>\w+)$"),
)


def read(path):
    try:
        return Path(path).read_text()
    except OSError:
        return ""


def run(*args):
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=3,
                                env={"LC_ALL": "C", "PATH": "/usr/sbin:/usr/bin:/sbin:/bin"})
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return result.stdout if result.returncode == 0 else ""


def parse_stat(text):
    """Per-CPU (total, idle, irq, softirq) ticks from /proc/stat."""
    cpus = {}
    for line in text.splitlines():
        m = re.match(r"cpu(\d+) (.*)", line)
        if m:
            t = [int(x) for x in m[2].split()[:8]]
            # user nice system idle iowait irq softirq steal
            cpus[m[1]] = (sum(t), t[3] + t[4], t[5], t[6])
    return cpus


def parse_softirqs(text):
    """NET_RX softirqs per CPU from /proc/softirqs."""
    lines = text.splitlines()
    if not lines:
        return {}
    cpus = [c.removeprefix("CPU") for c in lines[0].split()]
    for line in lines[1:]:
        name, _, values = line.partition(":")
        if name.strip() == "NET_RX":
            return {c: int(v) for c, v in zip(cpus, values.split())}
    return {}


def parse_softnet(text, cpus=None):
    """Per-CPU (dropped, time_squeeze) from /proc/net/softnet_stat.

    Rows are one per online CPU; since Linux 5.10 column 12 holds the CPU
    number. Older kernels list online CPUs in order.
    """
    out = {}
    for i, line in enumerate(text.split("\n")):
        cols = line.split()
        if len(cols) < 3:
            continue
        cpu = str(int(cols[12], 16)) if len(cols) > 12 else (cpus[i] if cpus and i < len(cpus) else str(i))
        out[cpu] = (int(cols[1], 16), int(cols[2], 16))
    return out


def parse_interrupts(text, match):
    """Per-CPU counts of the IRQs whose name contains any string in match."""
    lines = text.splitlines()
    if not lines or not match:
        return {}
    cpus = [c.removeprefix("CPU") for c in lines[0].split()]
    out = {}
    for line in lines[1:]:
        irq, _, rest = line.partition(":")
        if not irq.strip().isdigit():
            continue
        fields = rest.split()
        counts = [int(x) for x in fields[:len(cpus)] if x.isdigit()]
        description = " ".join(fields[len(cpus):])
        if any(re.search(rf"(?<![\w.]){re.escape(m)}(?!\w)", description) for m in match):
            out[f"{irq.strip()}:{fields[-1]}"] = dict(zip(cpus, counts))
    return out


def parse_ethtool(text):
    """Counters from ethtool -S."""
    out = {}
    for line in text.splitlines():
        key, sep, value = line.strip().rpartition(":")
        value = value.strip()
        if sep and key and value.isdigit() and "statistics" not in key.lower():
            out[key.strip()] = int(value)
    return out


def queue_key(name):
    """(direction, queue, metric) for a per-queue ethtool counter, else None.

    metric is "packets", "bytes", "drops" or None for other counters.
    """
    for pattern in QUEUE_NAMES:
        m = pattern.match(name)
        if m:
            metric = m["metric"].lower()
            if metric in ("packets", "cnt", "ucast_packets", "pkts"):
                kind = "packets"
            elif metric == "bytes":
                kind = "bytes"
            elif DROP_NAME.search(metric):
                kind = "drops"
            else:
                kind = None
            return m["dir"], int(m["q"]), kind
    return None


def irq_names(iface):
    """Strings that identify an interface's IRQs in /proc/interrupts."""
    names = [iface]
    device = (SYS_NET / iface / "device")
    if device.exists():
        # 0000:00:04.0 (in gve, mlx5 IRQ names), or virtio1 for virtio_net
        names.append(device.resolve().name)
    return names


def interface(iface):
    base = SYS_NET / iface / "statistics"
    stats = {}
    for key in ("rx_bytes", "tx_bytes", "rx_packets", "tx_packets") + DEVICE_DROPS:
        value = read(base / key).strip()
        if value.isdigit():
            stats[key] = int(value)
    if not stats:
        raise OSError(f"no interface {iface}")
    return dict(stats=stats, ethtool=parse_ethtool(run("ethtool", "-S", iface)))


def snapshot(ifaces, tracer=None):
    """Cumulative counters for the interfaces and every CPU."""
    stat = parse_stat(read(PROC / "stat"))
    interrupts = read(PROC / "interrupts")
    conntrack = read(PROC / "sys/net/netfilter/nf_conntrack_count").strip()
    conntrack_max = read(PROC / "sys/net/netfilter/nf_conntrack_max").strip()
    return dict(
        time=time.monotonic(),
        ifaces={i: interface(i) for i in ifaces},
        cpu=stat,
        net_rx=parse_softirqs(read(PROC / "softirqs")),
        softnet=parse_softnet(read(PROC / "net/softnet_stat"), sorted(stat, key=int)),
        irqs={i: parse_interrupts(interrupts, irq_names(i)) for i in ifaces},
        conntrack=(int(conntrack), int(conntrack_max)) if conntrack.isdigit() and conntrack_max.isdigit() else None,
        reasons=tracer() if tracer else None,
    )
