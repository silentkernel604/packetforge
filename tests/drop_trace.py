"""Privileged Linux integration check using a closed loopback UDP port."""
import socket
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"cmd/packetforge"))
import pf_drops
from packetforge import attach


def main():
    with pf_drops.trace(attach) as sample:
        before = pf_drops.host_snapshot(sample)
        if "unavailable" in before["trace"]:
            raise RuntimeError(before["trace"]["unavailable"])
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as receiver:
            receiver.bind(("127.0.0.1", 0))
            target = receiver.getsockname()
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
            sender.sendto(b"test", target)
        # Overflow a tiny local receive queue without sending off-host.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as receiver:
            receiver.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1024)
            receiver.bind(("127.0.0.1", 0))
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
                for _ in range(32):
                    sender.sendto(bytes(512), receiver.getsockname())
            result = pf_drops.report(before, pf_drops.host_snapshot(sample), {})
        print(pf_drops.render(result))
        assert result["host_reasons"].get("NO_SOCKET", 0) >= 1, "missing NO_SOCKET"
        assert result["host_socket_rcvbuff"], "missing SOCKET_RCVBUFF"
    print("PASS: kernel reported the closed UDP port and socket buffer drops")


if __name__ == "__main__":
    main()
