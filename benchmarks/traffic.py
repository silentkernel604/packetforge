import json
import subprocess
from contextlib import contextmanager
from pathlib import Path

MATRIX = json.loads((Path(__file__).parent/"profiles/matrix.json").read_text())
TCP = ["tcp-single", "tcp-multiple", "tcp-bidirectional"]


def flow_count(name, udp_flows=8):
    """Parallel streams per active direction."""
    if name == "multiple":
        return udp_flows
    return 4 if name == "tcp-multiple" else 1


def streams(name, pps, flows=8):
    mix = MATRIX[name]
    weight = sum(w for _, w in mix)
    flows = flow_count(name, flows)
    for port in range(2 if name == "bidirectional" else 1):
        for size, count in mix:
            for flow in range(flows):
                yield port, size, flow, pps*count/(weight*flows)


def summarize(stats, groups, seconds):
    sent = received = octets = 0
    sizes = {}
    delivery = {}
    offered = {}
    wire = {}
    sent_sizes = {}
    times = []
    for gid, (port, size) in groups.items():
        data = stats["flow_stats"][gid]
        tx = data["tx_pkts"][port]
        rx = data["rx_pkts"].get(1-port, 0)
        if tx <= 0 or not 0 <= rx <= tx:
            raise ValueError("invalid TRex counters or no transmission")
        offered[port] = offered.get(port, 0) + tx
        wire[port] = wire.get(port, 0) + tx*(size+20)*8
        bins = sent_sizes.setdefault(str(port), {})
        bins[str(size)] = bins.get(str(size),0)+tx
        sent += tx
        received += rx
        delivery[port] = delivery.get(port, 0) + rx
        octets += rx*size
        sizes[size] = sizes.get(size, 0) + rx
        avg = stats.get("latency", {}).get(gid, {}).get("latency", {}).get("average")
        if rx and isinstance(avg, (int, float)) and avg >= 0:
            times.append((avg, rx))
    latency = sum(t*n for t, n in times)/received if received and sum(n for _, n in times)==received else None
    return dict(tx_frame_counts=sent_sizes, tx_pps_by_port={p:n/seconds for p,n in offered.items()},
                tx_wire_gbps_by_port={p:n/seconds/1e9 for p,n in wire.items()},
                wire_gbps=(octets+20*received)*8/seconds/1e9,
                sent=sent, received=received, gbps=octets*8/seconds/1e9,
                mpps=received/seconds/1e6, loss_pct=100*(sent-received)/sent,
                latency_us=latency, frame_counts=sizes, delivered=[delivery[p] for p in sorted(delivery)],
                offered=[offered[p] for p in sorted(offered)])


@contextmanager
def trex(args, name):
    import trex.stl.api as stl
    client = stl.STLClient(server=args.trex)
    ports = [0, 1]
    active = ports if name == "bidirectional" else [0]
    groups = {}
    client.connect()
    try:
        server = client.get_server_version() if hasattr(client,"get_server_version") else {}
        client.acquire(ports=ports, force=False)
        if any(client.ports[p].streams for p in ports):
            raise ValueError("TRex ports 0 and 1 must be dedicated and empty")
        if hasattr(args, "macs"):
            for port in ports:
                info = client.get_port_attr(port)
                if (info["src_mac"].lower() != args.macs[port] or info["speed"] != 10
                        or info["link"] != "UP"):
                    raise ValueError("lab port MAC, speed or link mismatch")
        high = getattr(args, "mode", "functional") != "functional"
        stat = stl.STLFlowStats if high else stl.STLFlowLatencyStats
        try:
            for gid, (p, size, flow, rate) in enumerate(streams(name, args.pps, getattr(args, "flows", 8)), 1):
                mac = client.get_port_attr(1-p)["src_mac"]
                frame = (stl.Ether(dst=mac) /
                         stl.IP(src=f"198.18.{p}.{flow+1}", dst=f"198.18.{1-p}.1") /
                         stl.UDP(sport=12000+flow, dport=9000, chksum=0))
                frame = frame / (b"x"*(size-4-len(frame)))
                stream = stl.STLStream(packet=stl.STLPktBuilder(pkt=frame),
                                       mode=stl.STLTXCont(pps=rate),
                                       flow_stats=stat(pg_id=gid))
                client.add_streams(stream, ports=[p])
                groups[gid] = (p, size)
            client.clear_stats(ports=ports)

            def run():
                client.start(ports=active, duration=args.seconds)
                client.wait_on_traffic(ports=active, timeout=args.seconds+10, rx_delay_ms=200)
                result = summarize(client.get_pgid_stats(list(groups)), groups, args.seconds)
                result["engine_version"] = server.get("version") if isinstance(server,dict) else None
                result["load_met"] = all(abs(n/(args.pps*args.seconds)-1)<=0.005 for n in result["offered"])
                if high:
                    expected = args.percent/10
                    result["load_met"] &= all(
                        abs(value/expected-1) <= 0.005
                        for value in result["tx_wire_gbps_by_port"].values())
                return result
            yield run
        finally:
            running = [p for p in active if p in client.get_active_ports()]
            if running:
                client.stop(ports=running)
            client.remove_all_streams(ports=active)
    finally:
        client.disconnect(stop_traffic=False)


def iperf(args, name):
    cmd = ["iperf3", "-J", "-c", args.iperf, "-t", str(args.seconds),
           "-P", str(flow_count(name)), "-b", f"{getattr(args, 'tcp_mbps', 10)}M"]
    if getattr(args, "cloud", None):
        cmd[-1] = f"{args.stream_mbps}M"
        cmd.extend(["-B", args.source])
        if name == "udp-single":
            cmd.extend(["-u", "-l", "1200"])
    if name == "tcp-bidirectional":
        cmd.append("--bidir")
    if args.client:
        cmd = ["ssh", "-oBatchMode=yes", "-oConnectTimeout=5", "--", args.client] + cmd
    raw = subprocess.check_output(cmd, timeout=args.seconds+20)
    report = json.loads(raw)
    if getattr(args, "cloud", None):
        sockets = report["start"]["connected"]
        if not sockets or any(s["local_host"] != args.source or s["remote_host"] != args.iperf for s in sockets):
            raise ValueError("unexpected iperf endpoints")
    end = report["end"]
    parallel = report["start"]["test_start"]["num_streams"]
    if parallel != flow_count(name):
        raise ValueError("iperf3 parallel stream mismatch")
    summaries = [end["sum_received"]]
    if name == "tcp-bidirectional":
        summaries.append(end["sum_received_bidir_reverse"])
    rates = [v["bits_per_second"] for v in summaries]
    delivery = [v["bytes"] for v in summaries]
    if name == "udp-single":
        sent = end["sum_sent"]["packets"]
        received = delivery[0] // 1200
        if sent <= 0 or delivery[0] % 1200 or not 0 < received <= sent:
            raise ValueError("invalid UDP delivery")
        return dict(sent=sent, received=received, loss_pct=100*(sent-received)/sent,
                    gbps=rates[0]/1e9, parallel=parallel, receiver_bps=rates,
                    receiver_seconds=[summaries[0]["seconds"]], delivered=delivery,
                    engine_version=report["start"].get("version"))
    rtts = [s["sender"]["mean_rtt"] for s in end["streams"] if s["sender"].get("mean_rtt")]
    return dict(gbps=sum(rates)/1e9, parallel=parallel, receiver_bps=rates,
                receiver_seconds=[v["seconds"] for v in summaries],
                engine_version=report["start"].get("version"), delivered=delivery, tcp_rtt_us=sum(rtts)/len(rtts) if rtts else None)
