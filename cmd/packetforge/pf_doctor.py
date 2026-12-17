"""Passive prerequisites only. Never load a program or change a device."""
import ctypes.util
import json
import os
import platform
import shutil
import sys
from pathlib import Path

import pf_drops
from pf_inventory import fields, read, command
from pf_version import HERE, VERSION


def diagnose(profile):
    checks = []
    def check(name, ok, advice, required=False):
        state = "PASS" if ok else "FAIL" if required else "UNAVAILABLE" if ok is None else "WARN"
        checks.append(dict(check=name, state=state, guidance="" if ok else advice))

    check("Operating system",platform.system()=="Linux","Use Linux.",True)
    check("Python",sys.version_info >= (3,10),"Install Python 3.10 or later.",True)
    check("Kernel",platform.release() if platform.system()=="Linux" else None,"Use a Linux kernel with BPF support.",True)
    if profile in ("all","monitor","xdp","benchmark"):
        check("libbpf",ctypes.util.find_library("bpf")=="libbpf.so.1","Install libbpf1 or use --stats-only.",profile=="xdp")
        objects = ["xdp"] if profile=="xdp" else ["probe","drops","xdp"] if profile=="all" else ["probe","drops"]
        check("BPF objects",all((HERE/(f+".bpf.o")).is_file() for f in objects),"Build and install the probes.",True)
        caps = int(fields(read("/proc/self/status")).get("CapEff","0"),16)
        check("BPF permissions",bool(caps & (1<<39 | 1<<21)), "Use a trusted lab with BPF privileges or --stats-only.")
        check("Kernel BTF",Path("/sys/kernel/btf/vmlinux").is_file() or None,"Check kernel BTF support.")
        try:
            pf_drops.layout(read("/sys/kernel/tracing/events/skb/kfree_skb/format") or
                            read("/sys/kernel/debug/tracing/events/skb/kfree_skb/format") or "")
            fmt = True
        except OSError:
            fmt = None
        check("Tracefs drop reasons",fmt,"Check tracefs access and skb:kfree_skb format.")
        if profile in ("xdp","all"):
            check("XDP prerequisites",bool(caps & (1<<12)) and bool(shutil.which("ip")),
                  "Check CAP_NET_ADMIN, iproute2 and native driver support. No attach attempted.")
    if profile in ("all","dpdk"):
        check("DPDK EAL",ctypes.util.find_library("rte_eal"),"Install libdpdk-dev.",profile=="dpdk")
        check("Hugepages",int(fields(read("/proc/meminfo")).get("HugePages_Free",0))>0,
              "Review memory reservations on a dedicated lab host.")
    if profile in ("all","benchmark"):
        check("iperf3",shutil.which("iperf3"),"Install iperf3 for TCP.")
        check("TRex STL",any((Path(p)/"trex/stl/api.py").is_file() for p in
              sys.path+os.getenv("PYTHONPATH","").split(os.pathsep) if p) or None,"Provide the matching TRex client on PYTHONPATH.")
        check("Performance counters",shutil.which("perf") and read("/proc/sys/kernel/perf_event_paranoid") in ("-1","0"),
              "Check perf and host perf_event policy.")
    check("ethtool",shutil.which("ethtool"),"Install ethtool for NIC details.")
    stats = any("queue" in (command("ethtool","-S",p.name) or "").lower()
                for p in Path("/sys/class/net").glob("*") if p.name!="lo")
    check("NIC queue statistics",stats or None,"Check driver queue counters on the DUT.")
    code = 1 if any(c["state"]=="FAIL" for c in checks) else 0
    return dict(profile=profile,version=VERSION,checks=checks,
                status="BLOCKED" if code else "REVIEW" if any(c["state"]!="PASS" for c in checks) else "READY"),code


def doctor(args):
    data,code=diagnose(args.profile)
    if args.json:
        print(json.dumps(data,indent=2))
    else:
        print("PacketForge System Diagnostics")
        for item in data["checks"]:
            print("{check:<26} {state:<12} {guidance}".format(**item))
        print(args.profile, data["status"])
    return code
