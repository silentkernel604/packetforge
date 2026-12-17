"""Offline evidence review. Never starts traffic or configures a device."""
import json
from pathlib import Path
import statistics
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/"cmd/packetforge"),str(ROOT/"benchmarks")]
from traffic import MATRIX,TCP
from persistence import committed
from results import validate, eligible


def review(root):
    groups = {}
    for p in root.rglob("manifest.json"):
        run = json.loads(p.read_text())
        for entry in run.get("trials",[]):
            name = entry["file"]
            if Path(name).name != name or not name.endswith(".json"):
                raise ValueError("unsafe trial filename")
            row = json.loads((p.parent/name).read_text())
            validate(row)
            if row.get("environment") != "physical" or row["loopback"] or not eligible(row) or not committed(p.parent,name,row):
                continue
            key = (row["arch"],row["mode"],row["profile"],row["seconds"],row.get("pps"),
                   row.get("tcp_mbps"),row["flows"],row.get("fingerprint"),row.get("monitoring"))
            groups.setdefault(key,[]).append(row["gbps"])
    for arch in ("linux","xdp","dpdk"):
        for task in [*MATRIX,*TCP,"sustained","capacity"]:
            found = False
            for k,values in groups.items():
                if k[0]!=arch or (k[2] if k[1]=="functional" else k[1])!=task:
                    continue
                found=True
                print(json.dumps(dict(settings=k,n=len(values),median_gbps=statistics.median(values),
                    range_gbps=[min(values),max(values)],review="review raw evidence" if len(values)>=3 else "insufficient repeats")))
            if not found:
                print(json.dumps(dict(arch=arch,task=task,review="missing")))


if __name__=="__main__":
    review(Path(sys.argv[1]))
