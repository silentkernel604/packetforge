import tempfile
import sys
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root/"benchmarks"), str(root/"cmd/packetforge")]
from persistence import execution, publish, committed


class Runs(unittest.TestCase):
    def test_atomic_failure(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)/"a.json"
            publish(p,1)
            with patch("persistence.os.replace",side_effect=OSError), self.assertRaises(OSError):
                publish(p,2)
            self.assertEqual(json.loads(p.read_text()),1)
            self.assertEqual(list(p.parent.iterdir()),[p])

    def test_interruption(self):
        for exc,state in [(KeyboardInterrupt,"cancelled"),(RuntimeError,"failed")]:
            with tempfile.TemporaryDirectory() as td:
                directory = Path(td)/"out"
                with self.assertRaises(exc), execution(SimpleNamespace(output=directory),["64"]) as run:
                    row = {"engine":"trex"}
                    run.trial("one.json",row,True)
                    raise exc()
                self.assertEqual(json.loads((directory/"manifest.json").read_text())["state"],state)
                self.assertTrue((directory/"one.json").exists())
                self.assertFalse(committed(directory,"one.json",row))

class Telemetry(unittest.TestCase):
    def test_rates(self):
        from metrics import interval
        a = dict(time=1,cpu={"cpu0":(100,30)},irq_ticks={"cpu0":[5,10]},ram=20,irq={},
                 nic={"a/rx_errors":10,"a/rx_dropped":5,"a/driver/rx_q0_packets":20})
        b = dict(a,time=3,cpu={"cpu0":(200,70)},irq_ticks={"cpu0":[7,20]},
                 nic={"a/rx_errors":14,"a/rx_dropped":1,"a/driver/rx_q0_packets":60})
        result = interval(a,b)
        self.assertEqual(result["nic_per_s"],{"a/rx_errors":2})
        self.assertEqual(result["resets"],["a/rx_dropped"])
        self.assertEqual(result["queue_pps"]["a/driver/rx_q0_packets"],20)
        self.assertEqual(result["softirq_pct"]["cpu0"],10)
        self.assertEqual(result["irq_pct"]["cpu0"],2)
        with self.assertRaises(ValueError):
            interval(a,a)

    def test_fingerprint(self):
        from pf_inventory import fingerprint
        base = dict(cpu=dict(frequency_mhz=2000,threads=4),available_bytes=200)
        other = dict(cpu=dict(frequency_mhz=3000,threads=4),available_bytes=10)
        self.assertEqual(fingerprint(base),fingerprint(other))
        self.assertNotEqual(fingerprint(base),fingerprint(dict(other,kernel="changed")))
