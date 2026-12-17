#!/usr/bin/python3 -I
"""PacketForge Linux network monitor."""
import argparse
import ctypes as ct
import json
import math
import socket
import sys
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path

# The installed launcher runs with -I and imports only from its resolved directory.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import pf_drops
from pf_inventory import inventory

PROTO = ("TCP", "UDP", "ICMP", "Other")
SIZES = ("0-64", "65-128", "129-256", "257-512", "513-1514", "1515+")
WIDTH = len(PROTO) + len(SIZES)


@contextmanager
def attach(name, xdp=False, reason_offset=None):
    lib = ct.CDLL("libbpf.so.1", use_errno=True)
    ptr, num, string = ct.c_void_p, ct.c_int, ct.c_char_p

    def bind(fn, result, *args):
        f = getattr(lib, fn)
        f.argtypes, f.restype = args, result
        return f

    open_obj = bind("bpf_object__open_file", ptr, string, ptr)
    load = bind("bpf_object__load", num, ptr)
    close = bind("bpf_object__close", None, ptr)
    find = bind("bpf_object__find_program_by_name", ptr, ptr, string)
    fd = bind("bpf_program__fd", num, ptr)
    map_fd = bind("bpf_object__find_map_fd_by_name", num, ptr, string)
    lookup = bind("bpf_map_lookup_elem", num, num, ptr, ptr)
    cpus = bind("libbpf_num_possible_cpus", num)()
    filename = "xdp.bpf.o" if xdp else "probe.bpf.o"
    program = b"analyze" if xdp else b"observe"
    map_name = b"ingress" if xdp else b"traffic"
    width = XDP_WIDTH if xdp else WIDTH
    if reason_offset:
        filename, program = "drops.bpf.o", f"drop_{reason_offset}".encode()
        map_name, width = b"drop_reasons", pf_drops.BINS
    obj = open_obj(bytes(Path(__file__).resolve().with_name(filename)), None)
    if not obj:
        raise OSError(f"Cannot open {filename}. Run make first.")
    try:
        if cpus <= 0 or load(obj):
            raise OSError("Cannot load eBPF. Check kernel support and BPF privileges.")
        prog = find(obj, program)
        counters = map_fd(obj, map_name)
        if not prog or counters < 0:
            raise OSError("Missing probe or map")
        get_map = bind("bpf_object__find_map_by_name", ptr, ptr, string)
        table = get_map(obj, map_name)
        if not table or bind("bpf_map__value_size", ct.c_uint32, ptr)(table) != width * 8:
            raise OSError("Counter layout mismatch. Rebuild the probes.")
        data = (ct.c_uint64 * (width * cpus))()
        key = ct.c_uint32()

        def read():
            if lookup(counters, ct.byref(key), data):
                raise OSError("Failed to read eBPF counters")
            return list(data)

        if xdp or reason_offset:
            if reason_offset:
                create = bind("bpf_program__attach_tracepoint", ptr, ptr, string, string)
                link = create(prog, b"skb", b"kfree_skb")
            else:
                create = bind("bpf_program__attach_xdp", ptr, ptr, num)
                link = create(prog, socket.if_nametoindex(name))
            destroy = bind("bpf_link__destroy", num, ptr)
            if not link:
                raise OSError(ct.get_errno(), "Cannot attach skb:kfree_skb" if reason_offset else f"Cannot attach XDP to {name}")
            try:
                yield read
            finally:
                destroy(link)
            return

        # Protocol zero keeps the socket inactive until the filter is attached.
        with socket.socket(socket.AF_PACKET, socket.SOCK_RAW, 0) as sock:
            sock.setsockopt(socket.SOL_SOCKET, getattr(socket, "SO_ATTACH_BPF", 50), fd(prog))
            sock.bind((name, 3))  # ETH_P_ALL in Python's host byte order
            yield read
    finally:
        close(obj)


def snapshot(root, read):
    stats = root / "statistics"
    device = [int((stats / field).read_text()) for field in
              ("rx_bytes", "tx_bytes", "rx_packets", "tx_packets", "rx_dropped", "tx_dropped")]
    with open("/proc/stat") as f:
        ticks = list(map(int, f.readline().split()[1:9]))
    return time.monotonic(), device, (ticks[6], sum(ticks)), read()


def delta(old, new):
    return [max(0, b-a) for a, b in zip(old, new)]


def bits(value):
    for unit in ("bps", "Kbps", "Mbps", "Gbps", "Tbps"):
        if value < 1000 or unit == "Tbps":
            return f"{value:.2f} {unit}"
        value /= 1000


def chart(title, labels, values):
    total = sum(values)
    rows = ["", title]
    for label, value in zip(labels, values):
        share = value / total if total else 0
        bar = "█" * round(share * 20)
        rows.append(f"{label:<14} {bar:<20} {share:6.1%} {value:12,}")
    return rows


def render(name, speed, before, after):
    t, dev, cpu, raw = before
    now, updated, ticks, sample = after
    dt = now - t
    rx, tx, rp, tp, rd, td = delta(dev, updated)
    soft, total = delta(cpu, ticks)
    rows = [f"PACKETFORGE    {name}   /   {dt:.2f}s",
            "LINK SPEED     " + (bits(speed) if speed else "unknown"),
            f"DROPS          {rd+td:,}   (RX {rd:,} / TX {td:,})",
            "SOFTIRQ HOST   " + (f"{soft/total:.2%}" if total else "n/a"), "",
            "DIR       BIT RATE          BYTES/S            PPS     LINK USE"]
    for label, size, count in (("RX", rx, rp), ("TX", tx, tp)):
        rate = size * 8 / dt
        use = f"{rate/speed:.2%}" if speed else "n/a"
        rows.append(f"{label}   {bits(rate):>13} {size/dt:16,.0f} {count/dt:14,.0f} {use:>12}")
    if not sample:
        return "\n".join(rows + ["", "Stats only • eBPF disabled"])
    changes = delta(raw, sample)
    groups = [sum(changes[i::WIDTH]) for i in range(WIDTH)]
    counts = [sum(changes[i:i+4]) for i in range(0, len(changes), WIDTH)]
    rows += chart("PROTOCOL DISTRIBUTION   /   RX + TX", PROTO, groups[:4])
    rows += chart("PACKET SIZE   /   BYTES", SIZES, groups[4:])
    active = [i for i, n in enumerate(counts) if n]
    rows += chart("CPU DISTRIBUTION   /   PACKET SHARE",
                  [f"CPU {i}" for i in active], [counts[i] for i in active])
    rows.append(f"{len(counts)-len(active)} CPUs with zero observed packets")
    return "\n".join(rows)


XDP_WIDTH = WIDTH + 7


def render_xdp(name, speed, before, after):
    dt = after[0] - before[0]
    changes = delta(before[3], after[3])
    totals = [sum(changes[i::XDP_WIDTH]) for i in range(XDP_WIDTH)]
    packets = sum(totals[:4])
    rate = totals[-1] / dt
    use = f"{rate * 8 / speed:.2%}" if speed else "n/a"
    rows = [f"PACKETFORGE    {name}   /   XDP RX   /   {dt:.2f}s",
            f"RX PACKETS     {packets:,}   {packets/dt:,.0f} pps",
            f"RX BYTES       {totals[-1]:,}   {rate:,.0f} B/s   {bits(rate*8)}",
            f"LINK USE       {use}"]
    rows += chart("ETHERNET PAYLOAD", ("IPv4", "IPv6", "Other"), totals[10:13])
    rows += chart("PROTOCOL", PROTO, totals[:4])
    rows += chart("VLAN TAGS", ("Untagged", "Single", "Double+"), totals[13:16])
    rows += chart("FRAME SIZE   /   BYTES", SIZES, totals[4:10])
    return "\n".join(rows)


def main():
    cli = argparse.ArgumentParser(prog="packetforge")
    from pf_version import version
    cli.add_argument("--version", action="store_true")
    if sys.argv[1:] in (["version"],["--version"]):
        print(version())
        return
    commands = cli.add_subparsers(required=True, dest="command")
    commands.add_parser("version",help="display version and build metadata")
    doctor = commands.add_parser("doctor",help="read-only prerequisite checks")
    doctor.add_argument("--json",action="store_true")
    doctor.add_argument("--profile",choices=["all","monitor","benchmark","xdp","dpdk"],default="all")
    inspect = commands.add_parser("inspect", help="discover local hardware and kernel settings")
    inspect.add_argument("--output", type=Path, help="save inventory as JSON")
    drops = commands.add_parser("drops", help="device and host packet drop analysis")
    monitor = commands.add_parser("monitor", help="socket and device statistics")
    xdp = commands.add_parser("xdp", help="receive-side Ethernet analysis")
    for command in (monitor, xdp, drops):
        command.add_argument("-i", "--interface", required=True)
        command.add_argument("--interval", type=float, default=1, help="seconds per sample")
        command.add_argument("--once", action="store_true")
    xdp.set_defaults(stats_only=False)
    drops.add_argument("--stats-only", action="store_true", help="skip kernel tracing")
    monitor.add_argument("--stats-only", action="store_true", help="skip privileged eBPF metrics")
    args = cli.parse_args()
    if args.command == "doctor":
        from pf_doctor import doctor
        sys.exit(doctor(args))
    if args.command == "inspect":
        text = json.dumps(inventory(), indent=2)
        if args.output:
            args.output.write_text(text+"\n")
        else:
            print(text)
        return
    if not math.isfinite(args.interval) or args.interval < 0.1:
        cli.error("interval must be finite and at least 0.1 seconds")
    name = args.interface
    index = socket.if_nametoindex(name)
    root = Path("/sys/class/net") / name
    if args.command != "drops" and not args.stats_only and int((root / "type").read_text()) not in (1, 772):
        cli.error("use Ethernet or loopback for eBPF, or pass --stats-only")
    use_xdp = args.command == "xdp"
    display = render_xdp if use_xdp else render
    with ExitStack() as stack:
        drops_only = args.command == "drops"
        read = (lambda: []) if args.stats_only or drops_only else stack.enter_context(attach(name, use_xdp))
        if not use_xdp:
            sample = stack.enter_context(pf_drops.trace(attach, not args.stats_only))
            host, nic = pf_drops.host_snapshot(sample), pf_drops.device_snapshot(root)
        previous = snapshot(root, read)
        while True:
            time.sleep(args.interval)
            if socket.if_nametoindex(name) != index:
                raise OSError("Interface changed. Restart the monitor.")
            current = snapshot(root, read)
            try:
                speed = max(0, int((root / "speed").read_text())) * 1000000
            except (ValueError, OSError):
                speed = 0
            clear = sys.stdout.isatty() and not args.once
            output = (f"PACKETFORGE    {name}   /   {current[0]-previous[0]:.2f}s"
                      if drops_only else display(name, speed, previous, current))
            if not use_xdp:
                new_host, new_nic = pf_drops.host_snapshot(sample), pf_drops.device_snapshot(root)
                diff = {k:v-nic[k] for k,v in new_nic.items() if k in nic and v >= nic[k]}
                output += "\n"+pf_drops.render(pf_drops.report(host, new_host, diff))
                host, nic = new_host, new_nic
            print(("\033[H\033[2J" if clear else "") + output, flush=True)
            if args.once:
                break
            previous = current


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except (OSError, OverflowError) as exc:
        sys.exit(f"packetforge: {exc}")
