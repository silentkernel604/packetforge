"""Scoped two-port XDP attachment and end-to-end trial checks."""
import ctypes as ct
import json
import socket
import struct
import subprocess
from contextlib import ExitStack, contextmanager
from pathlib import Path

OBJECT = Path(__file__).resolve().parents[1] / "xdp/forwarder.bpf.o"


def device(name):
    return json.loads(subprocess.check_output(
        ["ip", "-j", "-d", "link", "show", "dev", name]))[0]


@contextmanager
def forward(names):
    if len(names) != 2 or len(set(names)) != 2:
        raise ValueError("select two distinct XDP lab interfaces")
    indices = []
    for name in names:
        info = device(name)
        if (info.get("xdp") or info.get("master") or info["link_type"] != "ether"
                or "UP" not in info["flags"]):
            raise ValueError(f"{name} must be up, standalone Ethernet with no XDP program")
        indices.append(info["ifindex"])
    if indices[0] == indices[1]:
        raise ValueError("interface aliases refer to the same port")

    lib = ct.CDLL("libbpf.so.1", use_errno=True)
    ptr, num, string = ct.c_void_p, ct.c_int, ct.c_char_p

    def bind(symbol, result, *args):
        fn = getattr(lib, symbol)
        fn.argtypes, fn.restype = args, result
        return fn

    load = bind("bpf_object__load", num, ptr)
    close = bind("bpf_object__close", None, ptr)
    find = bind("bpf_object__find_program_by_name", ptr, ptr, string)
    attach = bind("bpf_program__attach_xdp", ptr, ptr, num)
    destroy = bind("bpf_link__destroy", num, ptr)
    query = bind("bpf_xdp_query_id", num, num, ct.c_uint32, ptr)
    map_fd = bind("bpf_object__find_map_fd_by_name", num, ptr, string)
    lookup = bind("bpf_map_lookup_elem", num, num, ptr, ptr)
    update = bind("bpf_map_update_elem", num, num, ptr, ptr, ct.c_uint64)
    with ExitStack() as stack:
        obj = bind("bpf_object__open_file", ptr, string, ptr)(bytes(OBJECT), None)
        if not obj:
            raise OSError("build the forwarder with make first")
        stack.callback(close, obj)
        if load(obj):
            raise OSError(ct.get_errno(), "cannot load XDP forwarder")
        program = find(obj, b"pf_forward")
        pair = map_fd(obj, b"endpoints")
        counts = map_fd(obj, b"redirects")
        cpus = bind("libbpf_num_possible_cpus", num)()
        if not program or min(pair, counts) < 0 or cpus < 1:
            raise RuntimeError("incompatible forwarder object")
        fd = bind("bpf_program__fd", num, ptr)(program)
        fields = dict(line.split(":", 1) for line in Path(f"/proc/self/fdinfo/{fd}").read_text().splitlines())
        program_id = int(fields["prog_id"])
        for index in indices:
            # PACKET_MR_PROMISC membership expires with this non-receiving socket.
            sock = stack.enter_context(socket.socket(socket.AF_PACKET, socket.SOCK_RAW, 0))
            sock.setsockopt(263, 1, struct.pack("=IHH8s", index, 1, 0, b""))
            link = attach(program, index)
            if not link:
                raise OSError(ct.get_errno(), f"cannot acquire XDP link on ifindex {index}")
            stack.callback(destroy, link)

        def configure(values):
            if update(pair, ct.byref(ct.c_uint32()), (ct.c_uint32*2)(*values), 0):
                raise OSError(ct.get_errno(), "cannot update XDP pair")

        def sample():
            values = (ct.c_uint64*cpus)()
            totals, modes = [], []
            for slot, name in enumerate(names):
                info = device(name)
                xdp = info.get("xdp", {})
                attached = ct.c_uint32()
                if (info["ifindex"] != indices[slot]
                        or query(indices[slot], 0, ct.byref(attached))
                        or attached.value != program_id):
                    raise RuntimeError(f"forwarder identity changed on {name}")
                modes.append(xdp.get("mode"))
                if lookup(counts, ct.byref(ct.c_uint32(slot)), values):
                    raise OSError(ct.get_errno(), "cannot read XDP counters")
                totals.append(sum(values))
            return dict(program_id=program_id, modes=modes, redirects=totals)

        sample()
        configure(indices)
        stack.callback(configure, [0, 0])
        yield sample


def verify(before, after, delivered, both):
    if (before["program_id"], before["modes"]) != (after["program_id"], after["modes"]):
        raise RuntimeError("XDP attachment changed")
    changes = [b-a for a,b in zip(before["redirects"], after["redirects"])]
    if (len(changes) != 2 or min(changes) < 0 or max(changes) == 0
            or (both and min(changes) == 0) or not delivered or min(delivered) <= 0
            or (both and len(delivered) != 2)):
        raise RuntimeError("XDP traversal failed: check both ports, links and endpoint delivery")
    return dict(after, redirects=changes, delivered=delivered)
