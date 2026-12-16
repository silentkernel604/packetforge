"""Exercise the real PCAP poll mode driver without PCI devices or huge pages."""
import os
import signal
import struct
import subprocess
import tempfile
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "dpdk/packetforge-dpdk"
SIZES = (64, 65, 128, 129, 256, 257, 512, 513, 1514, 1515)


def write(path, frames):
    with path.open("wb") as f:
        f.write(struct.pack("<IHHIIII", 0xa1b2c3d4, 2, 4, 0, 0, 65535, 1))
        for frame in frames:
            f.write(struct.pack("<IIII", 1, 0, len(frame), len(frame)))
            f.write(frame)


def read(path):
    with path.open("rb") as f:
        header = f.read(24)
        assert len(header) == 24
        while record := f.read(16):
            size = struct.unpack("=IIII", record)[2]
            yield f.read(size)


def exercise(queues):
    cpus = sorted(os.sched_getaffinity(0))[:queues+1]
    assert len(cpus) == queues+1, "Need one CPU for control plus one per worker"
    cmd = [str(APP), "-l", ",".join(map(str, cpus)), "--no-pci", "--no-huge",
           "--no-shconf", "--no-telemetry", "-m", "128"]
    with tempfile.TemporaryDirectory() as td:
        expected = {}
        for port in range(2):
            args = [f"net_pcap{port}"]
            for q in range(queues):
                frames = [bytes([port+1, q, i]) + bytes(n-3)
                          for i, n in enumerate(SIZES)]
                write(Path(td)/f"in{port}{q}", frames)
                expected[1-port, q] = frames
                args.extend([f"rx_pcap=in{port}{q}", f"tx_pcap=out{port}{q}"])
            cmd.append("--vdev=" + ",".join(args))
        cmd.extend(["--", "--rxq", str(queues), "--txq", str(queues), "--burst", "8"])
        with subprocess.Popen(cmd, cwd=td, stdout=subprocess.PIPE, text=True) as proc:
            try:
                output, _ = proc.communicate(timeout=2.5)
            except subprocess.TimeoutExpired:
                proc.send_signal(signal.SIGTERM)
                try:
                    output, _ = proc.communicate(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    raise
        assert proc.returncode == 0, output
        final = output.split("Cumulative counters since start")[-1]
        for (port, q), frames in expected.items():
            assert list(read(Path(td)/f"out{port}{q}")) == frames
            total = sum(SIZES)
            assert (f"core={cpus[q+1]} txq={q} {1-port}->{port} rx=10 rx_bytes={total} "
                    f"tx=10 tx_bytes={total} drops=0") in final, final
        for port in range(2):
            assert f"NIC port={port} rx={10*queues} tx={10*queues}" in final, final
            assert (f"port={port} sizes 0-64={queues} 65-128={2*queues} "
                    f"129-256={2*queues} 257-512={2*queues} 513-1514={2*queues} "
                    f"1515+={queues}") in final, final
        print(f"PASS {queues} queue(s) per port, {20*queues} frames")


if __name__ == "__main__":
    exercise(1)
    exercise(2)
