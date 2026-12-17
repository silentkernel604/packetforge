"""Semantic checks shared by the trial writer and comparison reader."""
import math
import cloud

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


def check_numbers(value):
    """Reject non-finite JSON extensions even in optional telemetry."""
    if isinstance(value, (dict, list)):
        for child in value.values() if isinstance(value, dict) else value:
            check_numbers(child)
    elif type(value) is float and not math.isfinite(value):
        raise ValueError("non-finite measurement")
    elif type(value) is int and value.bit_length() > 1023:
        raise ValueError("number exceeds measurement range")


def validate(row):
    check_numbers(row)
    if not isinstance(row, dict):
        raise ValueError("expected a trial object")
    if row.get("status","completed") not in ("completed","inconclusive"):
        raise ValueError("incomplete measurement")
    if any(k in row and type(row[k]) is not bool for k in ("load_met","rss_stable")):
        raise ValueError("invalid evidence flag")
    if row.get("monitoring","detailed") not in ("minimal","standard","detailed"):
        raise ValueError("unknown monitoring profile")
    if "interfaces" in row and (not isinstance(row["interfaces"],list)
                               or not all(isinstance(v,str) for v in row["interfaces"])):
        raise ValueError("invalid interfaces")
    for key in ("tx_pps_by_port","tx_wire_gbps_by_port","tx_frame_counts","queue_validation"):
        if key in row and not isinstance(row[key],dict):
            raise ValueError(f"invalid {key}")
    if row.get("arch") == "xdp" and not valid_xdp(row):
        raise ValueError("unverified XDP sample")
    profile = row.get("profile")
    if "schema_version" not in row:
        # Historical iperf3 runs always used -P 4 for tcp-multiple.
        if profile in TCP:
            row["flows"] = flow_count(profile)
        raise ValueError("legacy measurement without schema is unverified")
    version = row["schema_version"]
    if type(version) is not int or version != VERSION:
        raise ValueError("unsupported benchmark schema version")
    cloud.validate(row)
    tcp = profile in TCP or profile == cloud.UDP
    if not (row.get("arch") in ("linux", "xdp", "dpdk")
            and row.get("mode") in ("functional", "sustained", "capacity")
            and isinstance(profile, str) and (tcp or profile in MATRIX)
            and row.get("engine") == ("iperf3" if tcp else "trex")
            and type(row.get("loopback")) is bool
            and counts([row.get("trial"), row.get("seconds"), row.get("flows"),
                        row.get("stream_mbps" if profile == cloud.UDP else "tcp_mbps" if tcp else "pps")], 4)
            and (2 <= row["flows"] <= 64 if profile == "multiple" else row["flows"] == flow_count(profile))
            and all(type(row.get(k)) in (float, int) and math.isfinite(row[k])
                    for k in ("timestamp", "gbps"))
            and row["timestamp"] > 0 and row["gbps"] >= 0):
        raise ValueError("invalid version 1 benchmark trial")
    if not measurement(row):
        raise ValueError("inconsistent measurement or missing raw evidence")


def close(value, expected):
    return (type(value) in (int, float) and value >= 0 and math.isfinite(value)
            and math.isclose(value, expected, rel_tol=1e-6, abs_tol=1e-12))


def measurement(r):
    from modes import rate
    profile, seconds = r["profile"], r["seconds"]
    directions = 2 if profile in ("bidirectional", "tcp-bidirectional") else 1
    rx = r.get("delivered")
    if not counts(rx, directions, 0) or seconds > 300:
        return False
    if r["loopback"] != ("lo" in (r.get("interfaces") or [])):
        return False
    if r["loopback"] and (r["engine"] != "iperf3" or r["arch"] != "linux"):
        return False
    if r["engine"] == "iperf3":
        forbidden = ["wire_gbps","mpps","pps","frame_counts"]
        if profile == cloud.UDP:
            sent, received = r.get("sent"), r.get("received")
            if (not counts([sent,received],2) or received > sent or rx[0] != received*1200
                    or not close(r.get("loss_pct"),100*(sent-received)/sent)):
                return False
            forbidden.append("tcp_mbps")
        else:
            forbidden.extend(["loss_pct","sent","received"])
        if (r["mode"] == "capacity" or any(r.get(k) is not None for k in forbidden)
                or type(r.get("parallel")) is not int or r["parallel"] != r["flows"]):
            return False
        times, rates = r.get("receiver_seconds"), r.get("receiver_bps")
        if not all(isinstance(v,list) and len(v)==directions for v in (times,rates)):
            return False
        return (all(type(t) in (int,float) and 0 < t <= seconds+20 and close(b, n*8/t)
                    for n,t,b in zip(rx,times,rates)) and close(r["gbps"],sum(rates)/1e9))
    tx, sent, received = r.get("offered"), r.get("sent"), r.get("received")
    if not (counts(tx,directions) and counts([sent,received],2,0) and sent == sum(tx)
            and received == sum(rx) and all(n <= m for n,m in zip(rx,tx))):
        return False
    sizes = {str(n) for n,_ in MATRIX[profile]}
    hist = r.get("frame_counts")
    if not isinstance(hist,dict) or set(hist) != sizes or not counts(list(hist.values()),len(sizes),0):
        return False
    octets = sum(int(k)*v for k,v in hist.items())
    if not (sum(hist.values()) == received and close(r.get("loss_pct"),100*(sent-received)/sent)
            and close(r.get("mpps"),received/seconds/1e6)
            and close(r["gbps"],octets*8/seconds/1e9)
            and close(r.get("wire_gbps"),(octets+20*received)*8/seconds/1e9)):
        return False
    high = r["mode"] != "functional"
    pct = r.get("percent")
    if high and (type(pct) is not int or not 1 <= pct <= 100 or seconds<5 or r["pps"] != rate(profile,pct)):
        return False
    if not high and (pct is not None or not 120<=r["pps"]<=12000 or seconds>60):
        return False
    ports = {str(i) for i in range(directions)}
    for key in ("tx_frame_counts","tx_pps_by_port","tx_wire_gbps_by_port"):
        if key in r and set(r[key]) != ports:
            return False
    met = True
    for i,n in enumerate(tx):
        if abs(n/(seconds*r["pps"])-1) > 0.005:
            met = False
        if "tx_pps_by_port" in r and not close(r["tx_pps_by_port"][str(i)],n/seconds):
            return False
        if high or "tx_frame_counts" in r:
            frames = r.get("tx_frame_counts",{}).get(str(i))
            if (not isinstance(frames,dict) or set(frames)!=sizes or
                    not counts(list(frames.values()),len(sizes),0) or sum(frames.values())!=n
                    or (directions==1 and any(hist[k]>frames[k] for k in hist))):
                return False
            wire = sum((int(k)+20)*v for k,v in frames.items())*8/seconds/1e9
            if (high or "tx_wire_gbps_by_port" in r) and not close(r.get("tx_wire_gbps_by_port",{}).get(str(i)),wire):
                return False
            if high:
                met &= abs(wire/(pct/10)-1)<=0.005
        elif "tx_wire_gbps_by_port" in r:
            if len(sizes)!=1 or not close(r["tx_wire_gbps_by_port"][str(i)],n*(int(next(iter(sizes)))+20)*8/seconds/1e9):
                return False
    return r.get("load_met", True if not high else None) is met


def eligible(row):
    from rss import distribution
    if row.get("load_met") is False or row.get("status","completed")!="completed":
        return False
    if row["profile"] != "multiple":
        return True
    saved = row.get("queue_validation") or {}
    actual = distribution(row.get("rss"),row.get("nic"),row.get("sent"),
                          arch=row["arch"],interfaces=row.get("interfaces"))
    return (row.get("rss_stable") is True and actual["eligible"]
            and all(saved.get(k)==actual.get(k) for k in ("port","eligible","rxq","workers")))
