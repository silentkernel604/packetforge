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
