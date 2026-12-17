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
                row = dict(engine="trex", profile="64", seconds=5, pps=1000, arch=arch, gbps=i)
                if arch == "xdp":
                    row["xdp_validation"] = {"preflight":{"redirects":[10,10]}, "trial":{"redirects":[20,0]}}
                (Path(td)/f"{i}.json").write_text(json.dumps(row))
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                runner.compare([Path(td)])
            self.assertIn("gbps,0.5,2,3",output.getvalue())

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
                observations = iter([sample(0,0), sample(*pre), sample(10,10), sample(10+result[0],10+result[1])])
                stack.enter_context(patch.object(runner.socket, "if_nametoindex", return_value=1))
                stack.enter_context(patch.object(runner, "snapshot"))
                stack.enter_context(patch.object(runner, "forward",
                                    return_value=contextlib.nullcontext(lambda: next(observations))))
                stack.enter_context(patch.object(runner, "trex", side_effect=lambda *_:
                                    contextlib.nullcontext(lambda: {"delivered":[10, 10]})))
                stack.enter_context(patch.object(runner, "measure",
                                    return_value={"delivered":[10, 10], "gbps":0.001}))
                if valid:
                    runner.run(args, ["bidirectional"])
                else:
                    with self.assertRaisesRegex(RuntimeError, "traversal failed"):
                        runner.run(args, ["bidirectional"])
                self.assertEqual(len(list(args.output.glob("*.json"))), int(valid))

    def test_missing_delivery_and_replaced_link(self):
        a = dict(program_id=1, modes=[1,1], redirects=[0,0])
        b = dict(a, redirects=[10,10])
        with self.assertRaises(RuntimeError):
            runner.verify(a, b, [10,0], True)
        with self.assertRaises(RuntimeError):
            runner.verify(a, dict(b, program_id=2), [10,10], True)
