"""Count kernel packet drops by reason with the skb:kfree_skb tracepoint.

The BPF program (bpf/drop_reasons.bpf.c) keeps a per-CPU histogram of drop
reason codes; no packet data leaves the kernel. Reason names come from the
running kernel's tracepoint format, so they match its version.
"""
import ctypes as ct
import re
from contextlib import contextmanager
from pathlib import Path

OBJECT = Path(__file__).resolve().with_name("drop_reasons.bpf.o")
BINS = 257  # codes 0-255, then one bucket for higher codes
FORMATS = ("/sys/kernel/tracing/events/skb/kfree_skb/format",
           "/sys/kernel/debug/tracing/events/skb/kfree_skb/format")
NOT_DROPS = ("NOT_DROPPED_YET", "CONSUMED", "MAX")


def layout(text):
    """Offset of the reason field and the reason names, from a format file."""
    match = re.search(r"field:[^;]*\breason;\s*offset:(\d+);\s*size:4;", text)
    names = {int(n, 0): name.removeprefix("SKB_DROP_REASON_")
             for n, name in re.findall(r'\{\s*(0x[\da-fA-F]+|\d+)\s*,\s*"([A-Z0-9_]+)"\s*\}', text)}
    if not match or int(match[1]) not in (20, 24, 28, 36) or not names:
        raise OSError("this kernel's skb:kfree_skb has no drop reason PacketForge can read")
    return int(match[1]), names


def format_text():
    for path in FORMATS:
        try:
            return Path(path).read_text()
        except OSError:
            continue
    raise OSError("cannot read the skb:kfree_skb tracepoint format: run as root, with tracefs "
                  "mounted at /sys/kernel/tracing")


def name_counts(raw, names):
    """Fold a per-CPU histogram into {reason name: count}, skipping non-drops."""
    counts = {}
    for code in range(BINS):
        name = names.get(code, "OTHER" if code == BINS - 1 else f"CODE_{code}")
        if name not in NOT_DROPS:
            counts[name] = counts.get(name, 0) + sum(raw[code::BINS])
    return counts


@contextmanager
def tracer():
    """Attach the tracepoint; yields a function that returns counts by reason."""
    offset, names = layout(format_text())
    lib = ct.CDLL("libbpf.so.1", use_errno=True)

    def fn(name, result, *args):
        f = getattr(lib, name)
        f.argtypes, f.restype = args, result
        return f

    p, i, s = ct.c_void_p, ct.c_int, ct.c_char_p
    open_file = fn("bpf_object__open_file", p, s, p)
    load = fn("bpf_object__load", i, p)
    close = fn("bpf_object__close", None, p)
    find_prog = fn("bpf_object__find_program_by_name", p, p, s)
    find_map = fn("bpf_object__find_map_fd_by_name", i, p, s)
    lookup = fn("bpf_map_lookup_elem", i, i, p, p)
    attach = fn("bpf_program__attach_tracepoint", p, p, s, s)
    destroy = fn("bpf_link__destroy", i, p)
    cpus = fn("libbpf_num_possible_cpus", i)()

    if not OBJECT.is_file():
        raise OSError(f"{OBJECT.name} is missing; run make")
    obj = open_file(str(OBJECT).encode(), None)
    if not obj:
        raise OSError(f"cannot open {OBJECT}")
    try:
        if cpus <= 0 or load(obj):
            raise OSError("cannot load the drop tracer: needs root (CAP_BPF and CAP_PERFMON)")
        prog = find_prog(obj, f"drop_{offset}".encode())
        table = find_map(obj, b"drop_reasons")
        if not prog or table < 0:
            raise OSError("drop tracer object is incomplete; rebuild it")
        link = attach(prog, b"skb", b"kfree_skb")
        if not link:
            raise OSError(ct.get_errno(), "cannot attach to skb:kfree_skb")
        data = (ct.c_uint64 * (BINS * cpus))()
        key = ct.c_uint32(0)

        def read():
            if lookup(table, ct.byref(key), data):
                raise OSError("cannot read drop counters")
            return name_counts(list(data), names)
        try:
            yield read
        finally:
            destroy(link)
    finally:
        close(obj)
