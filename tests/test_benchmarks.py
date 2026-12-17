import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"benchmarks"))
import runner
from metrics import metrics
from traffic import MATRIX, streams, summarize


class BenchmarkTests(unittest.TestCase):
    def test_timeline(self):
        from types import SimpleNamespace
        from timeline import Timeline
        with tempfile.TemporaryDirectory() as td:
            args = SimpleNamespace(output=Path(td), arch="dpdk", profile="multiple",
                                   loopback=False, timeline="test.jsonl")
            key = "0/polled/rx_q0_packets"

            def sample(t, total, idle, ram, count):
                return dict(time=t, cpu={"cpu0": (total, idle)}, ram=ram,
                            nic={key: count}, irq={"1:eth/CPU0": count}, power={}, ebpf={})

            first = sample(0, 0, 0, 40, 100)
            last = sample(2.01, 201, 110, 40, 220)
            with (args.output/args.timeline).open("x") as stream:
                timeline = Timeline(args, first, stream)
                timeline.record(sample(1, 100, 20, 90, 160))
                self.assertEqual(json.loads(timeline.live.read_text())["queues"][key], 60)
                timeline.record(sample(2, 200, 110, 42, 210))
                timeline.record(last, live=False)
            rows = list(map(json.loads, (args.output/args.timeline).read_text().splitlines()))
            self.assertEqual(timeline.summary["peak_cpu_pct"], {"cpu0": 80})
            self.assertEqual(timeline.summary["peak_ram_pct"], 90)
            self.assertEqual([r["nic"][key] for r in rows], [60, 50, 10])
            self.assertEqual(sum(r["interrupts"]["1:eth/CPU0"] for r in rows), 120)

    def test_monitor_abort(self):
        from types import SimpleNamespace
        from timeline import monitor
        import time
        with tempfile.TemporaryDirectory() as td:
            args = SimpleNamespace(output=Path(td), timeline="test.jsonl")
            with self.assertRaises(KeyboardInterrupt):
                with monitor(args, dict(time=time.monotonic(), ram=20), {}) as timeline:
                    timeline.live.write_text("{}")
                    raise KeyboardInterrupt
            self.assertFalse(timeline.live.exists())
            self.assertTrue(timeline.stream.closed)

    def test_matrix(self):
        self.assertEqual(len(MATRIX), 10)
        for name in MATRIX:
            plan = list(streams(name, 12000))
            self.assertEqual(sum(r[-1] for r in plan), 24000 if name=="bidirectional" else 12000)
        self.assertEqual(len(list(streams("multiple", 12000))), 8)
        self.assertEqual([r[-1] for r in streams("imix",12000)], [7000,4000,1000])

    def test_opposite_port(self):
        stats = {"flow_stats": {1: {"tx_pkts": {0:100}, "rx_pkts": {1:90}},
                                2: {"tx_pkts": {1:100}, "rx_pkts": {0:60}}},
                 "latency": {1: {"latency":{"average":10}}, 2: {"latency":{"average":20}}}}
        result = summarize(stats, {1:(0,64), 2:(1,128)}, 2)
        self.assertEqual(result["loss_pct"], 25)
        self.assertEqual(result["frame_counts"], {64:90, 128:60})
        self.assertEqual(result["latency_us"], 14)
        self.assertEqual(result["mpps"], 0.000075)
        self.assertEqual(result["gbps"], (90*64+60*128)*4/1e9)

    def test_counters(self):
        a = dict(cpu={"cpu0":(100,10)}, ram=25, irq={}, power={"pkg":(9000000,10000000)},
                 nic={"rx_queue_0":1}, time=1, ebpf={})
        b = dict(a, cpu={"cpu0":(200,30)}, power={"pkg":(3000000,10000000)},
                 nic={"rx_queue_0":21}, time=3)
        row = metrics(a,b,{"gbps":1,"received":20},200)
        self.assertEqual(row["cpu_pct"]["cpu0"],80)
        self.assertEqual(row["queues"]["rx_queue_0"],20)
        self.assertEqual(row["gbps_per_watt"],0.5)
        self.assertEqual(row["cycles_per_packet"],10)
        self.assertIsNone(row["interrupts"])
        self.assertIsNone(metrics(a,dict(b,power={}),{"gbps":1},None)["gbps_per_watt"])

    def test_compare(self):
        with tempfile.TemporaryDirectory() as td:
            for i,arch in enumerate(("linux","linux","xdp","dpdk")):
                row = dict(json.loads(Path(__file__).with_name("xdp-trial-v1.json").read_text()), arch=arch)
                (Path(td)/f"{i}.json").write_text(json.dumps(row))
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                runner.compare([Path(td)])
            self.assertIn("gbps,0.000512,0.000512,0.000512",output.getvalue())

    def test_trex_lifecycle(self):
        from types import SimpleNamespace
        from unittest.mock import MagicMock, patch
        from traffic import trex

        api = MagicMock()
        client = api.STLClient.return_value
        client.ports = {i: SimpleNamespace(streams={}) for i in (0, 1)}
        client.get_port_attr.return_value = {"src_mac": "02:00:00:00:00:01"}
        client.get_pgid_stats.return_value = {"flow_stats": {
            1: {"tx_pkts": {0:100}, "rx_pkts": {1:100}},
            2: {"tx_pkts": {1:100}, "rx_pkts": {0:100}}}}
        args = SimpleNamespace(trex="127.0.0.1", seconds=1, pps=1200)
        modules = {"trex": SimpleNamespace(stl=SimpleNamespace(api=api)),
                   "trex.stl": SimpleNamespace(api=api), "trex.stl.api": api}
        with patch.dict(sys.modules, modules):
            with trex(args, "bidirectional") as start:
                self.assertEqual(start()["received"], 200)
            client.remove_all_streams.assert_called_once_with(ports=[0,1])
            client.disconnect.assert_called_once()
            client.ports[0].streams = {1: "existing"}
            with self.assertRaises(ValueError), trex(args, "64"):
                self.fail("occupied port")
            self.assertEqual(client.remove_all_streams.call_count, 1)

    def test_reject_unverified_history(self):
        with tempfile.TemporaryDirectory() as td:
            (Path(td)/"old.json").write_text('{"arch":"xdp"}')
            with self.assertRaisesRegex(ValueError, "unverified"):
                runner.compare([Path(td)])

    def test_xdp_result_gate(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        def sample(a, b):
            return dict(program_id=10, modes=[1, 1], redirects=[a, b])

        for pre, result, valid in [
            ((10, 0), (10, 10), False),
            ((10, 10), (10, 0), False),
            ((10, 10), (10, 10), True),
        ]:
            with tempfile.TemporaryDirectory() as td, contextlib.ExitStack() as stack:
                args = SimpleNamespace(arch="xdp", interfaces=["a", "b"], no_bpf=True,
                                       seconds=5, pps=120, repeat=1, output=Path(td)/"out")
                observations = iter([sample(0,0), sample(*pre), sample(10,10), sample(10+60*result[0],10+60*result[1])])
                stack.enter_context(patch.object(runner.socket, "if_nametoindex", return_value=1))
                stack.enter_context(patch.object(runner, "snapshot"))
                stack.enter_context(patch.object(runner, "forward",
                                    return_value=contextlib.nullcontext(lambda: next(observations))))
                stack.enter_context(patch.object(runner, "trex", side_effect=lambda *_:
                                    contextlib.nullcontext(lambda: {"delivered":[10, 10], "offered":[10, 10]})))
                stack.enter_context(patch.object(runner, "measure",
                                    return_value={"delivered":[600,600],"offered":[600,600],"sent":1200,"received":1200,"gbps":.00098304,"frame_counts":{"512":1200},"loss_pct":0,"mpps":.00024,"wire_gbps":.00102144}))
                if valid:
                    runner.run(args, ["bidirectional"])
                    trial = json.loads((args.output/"bidirectional-1.json").read_text())
                    inventory = json.loads((args.output/trial["inventory_file"]).read_text())
                    self.assertEqual(inventory["benchmark"]["interfaces"], ["a", "b"])
                    self.assertEqual(inventory["inventory_version"], 1)
                else:
                    with self.assertRaisesRegex(RuntimeError, "traversal failed"):
                        runner.run(args, ["bidirectional"])
                self.assertEqual(len(list(args.output.glob("bidirectional-*.json"))), int(valid))

    def test_missing_delivery_and_replaced_link(self):
        a = dict(program_id=1, modes=[1,1], redirects=[0,0])
        b = dict(a, redirects=[10,10])
        with self.assertRaises(RuntimeError):
            runner.verify(a, b, [10,0], True)
        with self.assertRaises(RuntimeError):
            runner.verify(a, dict(b, program_id=2), [10,10], True)

class ModeTests(unittest.TestCase):
    def test_line_rate(self):
        from modes import rate
        self.assertEqual(rate("64",100),14880952)
        self.assertEqual(rate("1518",100),812743)
        self.assertEqual(len(list(streams("multiple",10000,64))),64)
        stats={"flow_stats":{1:{"tx_pkts":{0:12000},"rx_pkts":{1:12000}}}}
        r=summarize(stats,{1:(0,64)},1)
        self.assertEqual(r["wire_gbps"],0.008064)
        self.assertEqual(r["gbps"],0.006144)

    def test_binary_search(self):
        from modes import search
        def trial(pct, i):
            return dict(sent=100,received=99 if pct>73 and i==2 else 100,
                        wire_gbps=pct/10,mpps=pct,load_met=True)
        r=search("64",100,2,trial)
        self.assertEqual(r["highest_verified"]["percent"],73)
        self.assertLessEqual(len(r["steps"]),7)
        r=search("64",100,2,lambda p,i:dict(trial(p,i),load_met=False))
        self.assertEqual(r["status"],"inconclusive_load")
        self.assertIsNone(r["highest_verified"])
        self.assertEqual(search("64",50,2,trial)["highest_verified"]["percent"],50)

    def test_lab_control(self):
        from modes import configure
        from types import SimpleNamespace
        args=SimpleNamespace(mode="functional",pps=12001,lab=None,seconds=10,
                             repeat=2,percent=None,flows=8,tcp_mbps=10)
        with self.assertRaises(ValueError):
            configure(args,["64"])
        args.mode="capacity"
        args.pps=12000
        args.profiles=["64"]
        args.arch="linux"
        args.interfaces=["lab0","lab1"]
        args.trex="192.168.50.10"
        args.iperf=None
        with tempfile.TemporaryDirectory() as td:
            args.lab=Path(td)/"lab.json"
            lab=json.loads((runner.ROOT/"benchmarks/profiles/lab.example.json").read_text())
            args.lab.write_text(json.dumps(lab))
            with self.assertRaises(ValueError):
                configure(args,args.profiles)
            lab["isolated"]=True
            args.lab.write_text(json.dumps(lab))
            configure(args,args.profiles)
            self.assertEqual(args.percent,10)
            args.mode="sustained"
            args.percent=11
            with self.assertRaises(ValueError):
                configure(args,args.profiles)

    def test_capacity_loop(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as td,contextlib.ExitStack() as stack:
            args=SimpleNamespace(mode="capacity",arch="dpdk",seconds=5,repeat=2,
                                 interfaces=[],percent=4,output=Path(td)/"out",flows=8)
            stack.enter_context(patch.object(runner,"snapshot"))
            stack.enter_context(patch.object(runner,"trex",side_effect=lambda *_:
                contextlib.nullcontext(lambda:{"delivered":[1,1]})))
            def measured(a, *_):
                n = a.pps*a.seconds
                return summarize({"flow_stats":{1:{"tx_pkts":{0:n},"rx_pkts":{1:n}}}},
                                 {1:(0,64)},a.seconds) | {"load_met":True}
            stack.enter_context(patch.object(runner,"measure",side_effect=measured))
            with contextlib.redirect_stdout(io.StringIO()):
                runner.run(args,["64"])
                runner.compare([args.output])
            summary=json.loads((args.output/"capacity.json").read_text())
            self.assertTrue((args.output/summary["inventory_file"]).exists())
            self.assertEqual(summary["highest_verified"]["percent"],4)
            self.assertEqual(len(list(args.output.glob("64-*.json"))),6)

    def test_per_direction_load_and_mac_guard(self):
        from types import SimpleNamespace
        from unittest.mock import MagicMock, patch
        from traffic import trex
        from modes import rate

        api = MagicMock()
        client = api.STLClient.return_value
        client.ports = {p: SimpleNamespace(streams={}) for p in (0, 1)}
        macs = ["02:00:00:00:00:01", "02:00:00:00:00:02"]
        client.get_port_attr.side_effect = lambda p: dict(src_mac=macs[p],speed=10,link="UP")
        pps = rate("bidirectional", 10)
        args = SimpleNamespace(mode="capacity",trex="127.0.0.1",seconds=10,pps=pps,
                               percent=10,macs=macs[::-1])
        modules = {"trex": SimpleNamespace(stl=SimpleNamespace(api=api)),
                   "trex.stl": SimpleNamespace(api=api), "trex.stl.api": api}
        with patch.dict(sys.modules, modules):
            with self.assertRaises(ValueError), trex(args,"bidirectional"):
                self.fail("accepted swapped MACs")
            client.start.assert_not_called()
            args.macs=macs
            for multiplier, expected in [(1,True),(0.993,False)]:
                counts = (pps*10, int(pps*10*multiplier))
                client.get_pgid_stats.return_value={"flow_stats":{
                    p+1:dict(tx_pkts={p:n},rx_pkts={1-p:n}) for p,n in enumerate(counts)}}
                with trex(args,"bidirectional") as start:
                    self.assertEqual(start()["load_met"],expected)
            api.STLFlowLatencyStats.assert_not_called()

class QueueTests(unittest.TestCase):
    def evaluate(self, counts, workers=4):
        from rss import distribution
        config={"0":{"rxq":len(counts), "workers":workers}}
        counters={f"0/polled/rx_q{i}_packets":n for i,n in enumerate(counts)}
        counters["0/stats/q_ipackets_0"]=100
        counters["0/xstats/rx_q0_packets"]=100
        return distribution(config,counters,100)

    def test_queue_evidence(self):
        self.assertEqual(self.evaluate([25]*4)["shares_pct"],[25]*4)
        self.assertTrue(self.evaluate([25]*4)["eligible"])
        self.assertEqual(self.evaluate([100,0,0,0])["status"],"idle_queue")
        self.assertEqual(self.evaluate([97,1,1,1])["status"],"skewed")
        self.assertEqual(self.evaluate([25]*4,1)["status"],"single_worker")
        self.assertEqual(self.evaluate([25]*4,2)["worker_packets"],[50,50])
        self.assertEqual(self.evaluate([1]*4)["status"],"traffic_mismatch")
        self.assertEqual(self.evaluate([100],1)["status"],"single_queue")

    def test_linux_counts_and_missing_data(self):
        from rss import distribution
        config={"eth0":{"rxq":2}}
        stats={"eth0/driver/rx_queue_0_packets":50,"eth0/driver/rx_queue_1_bytes":50}
        self.assertFalse(distribution(config,stats,100)["eligible"])
        stats["eth0/driver/rx_queue_1_packets"]=50
        self.assertTrue(distribution(config,stats,100)["eligible"])

    def test_invalid_queues_stop_search(self):
        from modes import search
        def run(pct,trial):
            return {"load_met":True, "queue_validation":self.evaluate([100,0,0,0])}
        self.assertEqual(search("multiple",50,2,run)["status"],"inconclusive_queues")

    def test_secondary_port_must_be_complete(self):
        from rss import distribution
        for source in ("driver", "polled"):
            cfg = {"a": {"rxq": 2}, "b": {"rxq": 2}}
            nic = {f"a/{source}/rx_q{i}_packets": 50 for i in range(2)}
            for value in (None, 0, 35):
                if value is not None:
                    nic[f"b/{source}/rx_q0_packets"] = value
                self.assertEqual(distribution(cfg, nic, 100)["status"], "incomplete_counters")
            nic[f"b/{source}/rx_q1_packets"] = 0
            self.assertEqual(distribution(cfg, nic, 100)["status"], "traffic_mismatch")
            nic[f"b/{source}/rx_q0_packets"] = 0
            self.assertTrue(distribution(cfg, nic, 100)["eligible"])


class ResultTests(unittest.TestCase):
    def setUp(self):
        self.row = json.loads(Path(__file__).with_name("xdp-trial-v1.json").read_text())

    def test_published_schema(self):
        try:
            from jsonschema import Draft202012Validator
        except ImportError:
            self.skipTest("install jsonschema to check the published schema")
        schema = json.loads((Path(runner.__file__).parent/"trial-v1.schema.json").read_text())
        Draft202012Validator.check_schema(schema)
        validator = Draft202012Validator(schema)
        validator.validate(self.row)
        self.assertFalse(validator.is_valid(dict(self.row, schema_version=2)))
        self.assertFalse(validator.is_valid(dict(self.row, xdp_validation={})))

    def test_version(self):
        runner.validate(self.row)
        for version in (True, 0, 2, None, "1"):
            with self.assertRaisesRegex(ValueError, "schema version"):
                runner.validate(dict(self.row, schema_version=version))
        for key in ("trial", "seconds", "mode", "flows", "timestamp", "gbps", "pps"):
            with self.assertRaises(ValueError):
                runner.validate({k:v for k,v in self.row.items() if k != key})

    def test_saved_xdp_evidence(self):
        proof = self.row["xdp_validation"]
        for stage in ("preflight", "trial"):
            for value in (None, True, {}, [], *[
                    dict(proof[stage], **change) for change in [
                        dict(program_id=9), dict(modes=[2, 1]), dict(redirects=[1, 0]),
                        dict(delivered=[False]), dict(offered=[]), dict(redirects=[0, 5000])]]):
                with self.assertRaisesRegex(ValueError, "unverified"):
                    runner.validate(dict(self.row, xdp_validation=dict(proof, **{stage: value})))
        with self.assertRaises(ValueError):
            runner.validate(dict(self.row, received=50))

    def test_xdp_attribution(self):
        a = dict(program_id=1, modes=[1,1], redirects=[20,30], redirect_bytes=[0,0])
        for delta in ([1,0], [0,100], [100,1], [101,0]):
            b = dict(a, redirects=[n+d for n,d in zip(a["redirects"], delta)])
            with self.assertRaises(RuntimeError):
                runner.verify(a,b,[90],False,offered=[100])
        runner.verify(a,dict(a, redirects=[116,30]),[90],False,offered=[100])
        b = dict(a, redirects=[120,40], redirect_bytes=[150000,640])
        runner.verify(a,b,[140000],False,tcp=True)
        with self.assertRaises(RuntimeError):
            runner.verify(a,b,[160000],False,tcp=True)

    def test_tcp_metadata(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from traffic import iperf
        args = SimpleNamespace(iperf="127.0.0.1", seconds=5, client=None)
        raw = json.dumps({"end":{"sum_received":{"bytes":10,"bits_per_second":16,"seconds":5},
                                 "sum_received_bidir_reverse":{"bytes":10,"bits_per_second":16,"seconds":5},"streams":[]}})
        for name, expected in (("tcp-single",1), ("tcp-multiple",4), ("tcp-bidirectional",1)):
            with patch("traffic.subprocess.check_output", return_value=json.dumps(dict(json.loads(raw),start={"test_start":{"num_streams":expected}}))) as execute:
                iperf(args,name)
            cmd = execute.call_args.args[0]
            self.assertEqual(int(cmd[cmd.index("-P")+1]), expected)
            legacy = dict(profile=name, engine="iperf3", flows=1)
            with self.assertRaisesRegex(ValueError,"legacy"):
                runner.validate(legacy)
            self.assertEqual(legacy["flows"], expected)
            self.assertEqual(runner.flow_count(name), expected)

    def test_invalid_optional_numbers(self):
        for n in (float("nan"), float("inf"), -(10**500)):
            with self.assertRaisesRegex(ValueError, "non-finite|range"):
                runner.validate(dict(self.row, samples=[{"cpu": n}]))

    def test_shared_trials(self):
        root = Path(__file__).parent/"fixtures/trials"
        for item in json.loads((root/"manifest.json").read_text()):
            with self.subTest(file=item["file"]):
                try:
                    row = json.loads((root/item["file"]).read_text())
                    runner.validate(row)
                    valid = runner.eligible(row)
                except ValueError:
                    valid = False
                self.assertEqual(valid, item["valid"])
                self.assertEqual(valid and not row["loopback"] and row.get("network_path") != "direct", item["comparable"])
