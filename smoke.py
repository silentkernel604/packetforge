"""Optional privileged integration test on local loopback."""
import socket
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
