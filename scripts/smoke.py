"""Optional privileged integration test on local loopback."""
import socket
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cmd" / "packetforge"))
from packetforge import attach, delta, WIDTH

with attach("lo") as read, socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
    sock.bind(("127.0.0.1", 0))
    before = read()
    sock.sendto(b"test", sock.getsockname())
    assert sock.recv(4) == b"test"
    changes = delta(before, read())
    assert sum(changes[1::WIDTH]) >= 1, "Missing UDP observation"
    assert sum(changes[4::WIDTH]) >= 1, "Missing small packet observation"
    print("Loopback UDP observed by eBPF")

# Explicit opt-in because XDP attaches to the device itself.
if "--xdp" in sys.argv:
    from packetforge import XDP_WIDTH
    with attach("lo", xdp=True) as read, socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.settimeout(2)
        sock.bind(("127.0.0.1", 0))
        before = read()
        sock.sendto(b"test", sock.getsockname())
        assert sock.recv(4) == b"test"
        changes = delta(before, read())
        assert sum(changes[1::XDP_WIDTH]) >= 1, "Missing XDP UDP observation"
        assert sum(changes[10::XDP_WIDTH]) >= 1, "Missing XDP IPv4 observation"
        print("XDP observed and passed loopback IPv4 UDP")
