"""Check what PacketForge can see on this machine. Changes nothing."""
import ctypes.util
import os
import shutil
import sys

from . import drops
from .counters import SYS_NET, parse_ethtool, queue_key, run


def checks():
    out = []

    def check(name, ok, missing):
        out.append((name, "ok" if ok else "missing", "" if ok else missing))

    check("Linux", sys.platform == "linux", "PacketForge reads Linux /proc and /sys.")
    check("Python 3.10+", sys.version_info >= (3, 10), "Install Python 3.10 or later.")
    check("ethtool", shutil.which("ethtool"), "Install ethtool for driver and per-queue counters.")
    check("iperf3", shutil.which("iperf3"), "Install iperf3 to run transfers (only needed for `run`).")
    check("root", os.geteuid() == 0, "Run as root to trace kernel drop reasons; everything else works without.")
    check("libbpf", ctypes.util.find_library("bpf"), "Install libbpf1 to trace kernel drop reasons.")
    check("drop tracer built", drops.OBJECT.is_file(), "Run make.")
    try:
        drops.layout(drops.format_text())
        traced = True
    except OSError:
        traced = False
    check("skb:kfree_skb drop reasons", traced, "Needs Linux 5.17+ and readable tracefs (root).")
    for iface in sorted(p.name for p in SYS_NET.iterdir() if p.name != "lo"):
        counters = parse_ethtool(run("ethtool", "-S", iface))
        kinds = {queue_key(k)[2] for k in counters if queue_key(k)}
        queues = len(list((SYS_NET / iface / "queues").glob("rx-*")))
        detail = "per-queue " + "/".join(sorted(k for k in kinds if k)) if kinds - {None} else ""
        check(f"{iface}: {queues} rx queue(s) {detail}".rstrip(), kinds - {None},
              "No per-queue counters from the driver; queue interrupts are shown instead.")
    return out


def doctor():
    rows = checks()
    for name, state, advice in rows:
        print(f"{name:<44} {state:<8} {advice}")
    return 0
