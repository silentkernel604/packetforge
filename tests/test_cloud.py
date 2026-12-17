import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"benchmarks"))
import cloud
import runner


class CloudTests(unittest.TestCase):
    def test_per_stream_budget(self):
        for profile, streams in (("tcp-single",1),("tcp-bidirectional",2),("tcp-multiple",4),("udp-single",1)):
            self.assertTrue(cloud.budget(5,profile,5*streams,None))
            self.assertFalse(cloud.budget(5,profile,5*streams-1,None))
            self.assertFalse(cloud.budget(5,profile,5*streams,5*streams-1))
        for invalid in (True,0,-1,None,2.5):
            self.assertFalse(cloud.budget(invalid,"tcp-single",10,20))

    def test_reject_unsafe_configuration_before_run(self):
        with tempfile.TemporaryDirectory() as directory:
            cfg = Path(directory)/"lab.json"
            source = dict(isolated=True, path="direct", interfaces=["test0"], budget_mbps=10,
                          server="10.83.0.30", source="10.83.0.10")
            command = ["runner","run","linux","--cloud",str(cfg),"--interfaces","test0",
                       "--iperf",source["server"],"--profiles","tcp-multiple","--stream-mbps","2",
                       "--output",directory]
            for change in (dict(isolated=False),dict(source="192.0.2.1"),dict(budget_mbps=7),
                           dict(interfaces=["other"]),dict(server="10.83.0.10"),dict(path="routed")):
                cfg.write_text(json.dumps(source | change))
                with patch.object(sys,"argv",command), contextlib.redirect_stderr(io.StringIO()), \
                        patch.object(runner,"run") as run, self.assertRaises(SystemExit):
                    runner.main()
                run.assert_not_called()

    def test_wrong_route(self):
        a = SimpleNamespace(source="10.83.0.10",iperf="10.83.0.30",network_path="direct",interfaces=["test0"])
        with patch.object(cloud,"route",return_value="mgmt"), self.assertRaisesRegex(ValueError,"path"):
            cloud.observe(a)

    def test_reset_and_reverse_delivery(self):
        a = SimpleNamespace(interfaces=["left","right"],source="10.81.0.10",iperf="10.82.0.30")
        for counters in ([101,9,101,101],[101,101,11,101],[101,101,101,11]):
            with self.assertRaises(ValueError):
                cloud.evidence(a,[10]*4,counters,[80,80])

    def test_environment_groups_and_csv(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            base = Path(__file__).parent/"fixtures/trials/valid"
            row = json.loads((base/"tcp-single.json").read_text())
            for env in ("physical","virtual-lab"):
                (out/(env+".json")).write_text(json.dumps(dict(row,environment=env)))
            for name in ("cloud-direct.json","cloud-routed.json"):
                (out/name).write_bytes((base/name).read_bytes())
            csv = io.StringIO()
            with contextlib.redirect_stdout(csv), contextlib.redirect_stderr(io.StringIO()):
                runner.compare([out])
            self.assertIn("cloud-vm,routed,20,50,10,samples,1",csv.getvalue())
            self.assertNotIn("cloud-vm,direct",csv.getvalue())
            self.assertEqual(csv.getvalue().count(",samples,1,"),3)
