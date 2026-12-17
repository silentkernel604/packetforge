"""Run only inside the disposable network namespace created by make test-xdp-pair."""
import os
import socket
import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root/"benchmarks"), str(root/"cmd/packetforge")]
from forwarding import forward, verify, device
from packetforge import attach


def ip(*args):
    subprocess.run(["ip", "link", *args], check=True)


def main():
    ports = ["dut0", "dut1"]
    peers = ["peer0", "peer1"]
    with ExitStack() as stack:
        endpoints = []
        for port, peer in zip(ports, peers):
            ip("add", port, "type", "veth", "peer", "name", peer)
            stack.callback(ip, "del", port)
            for name in [port, peer]:
                # Keep IPv6 autoconfiguration out of exact redirect counts.
                disable = Path("/proc/sys/net/ipv6/conf") / name / "disable_ipv6"
                if disable.exists():
                    disable.write_text("1")
                ip("set", name, "up")
            # Native veth redirects need an XDP-capable receiving peer.
            stack.enter_context(attach(peer, xdp=True))
            sock = stack.enter_context(socket.socket(socket.AF_PACKET, socket.SOCK_RAW,
                                                      socket.htons(0x88B5)))
            sock.bind((peer, 0x88B5))
            sock.settimeout(3)
            endpoints.append(sock)

        with attach(ports[1], xdp=True):
            try:
                with forward(ports):
                    raise RuntimeError("accepted an occupied XDP hook")
            except ValueError:
                if not device(ports[1]).get("xdp"):
                    raise RuntimeError("displaced an existing program")

        with forward(ports) as sample:
            before = sample()
            delivered = []
            for i in (0, 1):
                src, dst = endpoints[i], endpoints[1-i]
                frame = dst.getsockname()[4] + src.getsockname()[4] + b"\x88\xb5" + os.urandom(64)
                src.send(frame)
                data, address = dst.recvfrom(2048)
                if data != frame or address[2] == socket.PACKET_OUTGOING:
                    raise RuntimeError("unexpected frame or direction")
                delivered.append(1)
            print("PASS", verify(before, sample(), delivered, True, offered=[1, 1]))
        if any(device(p).get("xdp") for p in ports):
            raise RuntimeError("forwarder still attached")


if __name__ == "__main__":
    main()
