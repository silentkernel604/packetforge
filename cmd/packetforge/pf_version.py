"""Resolve both installed and source-tree builds without relying on cwd."""
import platform
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE if (HERE/"VERSION").exists() else HERE.parents[1]
VERSION = (ROOT/"VERSION").read_text().strip()
SCHEMA = 1


def commit():
    if (ROOT/"COMMIT").exists():
        return (ROOT/"COMMIT").read_text().strip()
    if (ROOT/".git").exists():
        try:
            return subprocess.check_output(["git","-C",str(ROOT),"rev-parse","HEAD"],
                                           stderr=subprocess.DEVNULL,text=True,timeout=2).strip()
        except (OSError, subprocess.SubprocessError):
            pass
    return "unknown"


def version():
    machine = {"x86_64":"amd64","aarch64":"arm64"}.get(platform.machine(),platform.machine())
    return f"PacketForge v{VERSION}\nGit commit: {commit()}\nArchitecture: linux/{machine}\nBenchmark schema: {SCHEMA}"
