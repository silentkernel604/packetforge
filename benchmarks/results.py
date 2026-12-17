"""Semantic checks shared by the trial writer and comparison reader."""
import math

from forwarding import counts, valid_stage
from traffic import MATRIX, TCP, flow_count

VERSION = 1


def valid_xdp(row):
    proof = row.get("xdp_validation")
    ports = row.get("interfaces")
    if (not isinstance(proof, dict) or not isinstance(ports, list) or len(ports) != 2
            or not all(isinstance(p, str) and p and p != "lo" for p in ports)
            or ports[0] == ports[1] or row.get("loopback") is not False):
        return False
    pre, trial = proof.get("preflight"), proof.get("trial")
    tcp = row.get("engine") == "iperf3"
    profile = row.get("profile")
    both = profile in ("bidirectional", "tcp-bidirectional")
    size = 2 if both else 1
    if not (valid_stage(pre, True, tcp) and valid_stage(trial, both, tcp)
            and pre["program_id"] == trial["program_id"] and pre["modes"] == trial["modes"]
            and counts(row.get("delivered"), size) and trial["delivered"] == row["delivered"]):
        return False
    if tcp:
        return profile in TCP
    return (row.get("engine") == "trex" and isinstance(profile, str) and profile in MATRIX
            and counts(row.get("offered"), size) and row["offered"] == trial["offered"]
            and counts([row.get("sent"), row.get("received")], 2)
            and row["sent"] == sum(row["offered"]) and row["received"] == sum(row["delivered"]))


def validate(row):
    if not isinstance(row, dict):
        raise ValueError("expected a trial object")
    if row.get("arch") == "xdp" and not valid_xdp(row):
        raise ValueError("unverified XDP sample")
    profile = row.get("profile")
    if "schema_version" not in row:
        # Historical iperf3 runs always used -P 4 for tcp-multiple.
        if profile in TCP:
            row["flows"] = flow_count(profile)
        return
    version = row["schema_version"]
    if type(version) is not int or version != VERSION:
        raise ValueError("unsupported benchmark schema version")
    tcp = profile in TCP
    if not (row.get("arch") in ("linux", "xdp", "dpdk")
            and row.get("mode") in ("functional", "sustained", "capacity")
            and isinstance(profile, str) and (tcp or profile in MATRIX)
            and row.get("engine") == ("iperf3" if tcp else "trex")
            and type(row.get("loopback")) is bool
            and counts([row.get("trial"), row.get("seconds"), row.get("flows"),
                        row.get("tcp_mbps" if tcp else "pps")], 4)
            and (2 <= row["flows"] <= 64 if profile == "multiple" else row["flows"] == flow_count(profile))
            and all(type(row.get(k)) in (float, int) and math.isfinite(row[k])
                    for k in ("timestamp", "gbps"))
            and row["timestamp"] > 0 and row["gbps"] >= 0):
        raise ValueError("invalid version 1 benchmark trial")
