import json
import sys
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"cmd/packetforge"))
import pf_inventory as hw
import pf_drops as drops


class HardwareTests(unittest.TestCase):
    def test_cloud_allowlist(self):
        data = {"v1": {"cloud_name":"gce", "region":"lab", "instance_id":"private"},
                "ds":{"meta_data":{"instance":{"machineType":"types/n2-standard-4"}}}}
        with patch.object(hw, "read", return_value=json.dumps(data)):
            info = hw.cloud_info(None, {})
        self.assertEqual(info["instance_type"], "n2-standard-4")
        self.assertNotIn("private", json.dumps(info))

    def test_nic_inventory(self):
        with tempfile.TemporaryDirectory() as td:
            dev = Path(td)/"eth0"
            (dev/"queues/rx-0").mkdir(parents=True)
            (dev/"speed").write_text("10000")
            results = {"-i":"driver: test\nversion: 2\nfirmware-version: 3",
                       "-k":"Features for eth0:\ntx-checksumming: on",
                       "-x":"0: 0 1\nRSS hash key:\nsecret\nRSS hash function:\ntoeplitz: on"}
            with patch.object(hw, "command", side_effect=lambda tool, flag, *args: results.get(flag)):
                nic = hw.nic_info(dev, "")
            self.assertEqual(nic["driver_version"], "2")
            self.assertEqual(nic["firmware"], "3")
            self.assertEqual(nic["speed_mbps"], 10000)
            self.assertEqual(nic["rx_queues"], 1)
            self.assertEqual(nic["offloads"], {"tx-checksumming":"on"})
            self.assertNotIn("secret", json.dumps(nic))
            self.assertIn("toeplitz", nic["rss"]["indirection"])

    def test_cpu_smt(self):
        def fake(path):
            if str(path) == "/proc/cpuinfo":
                return "processor: 0\nmodel name: Sample\n\nprocessor: 1"
            return {"thread_siblings_list":"0-1", "scaling_cur_freq":"2600000",
                    "scaling_governor":"performance"}.get(path.name)
        with patch.object(hw, "read", side_effect=fake):
            cpu = hw.cpu_info()
        self.assertEqual((cpu["cores"], cpu["threads"]), (1,2))
        self.assertEqual(cpu["logical_cpus"]["0"]["frequency_mhz"], 2600)
        self.assertEqual(cpu["logical_cpus"]["1"]["governor"], "performance")


class DropTests(unittest.TestCase):
    fmt = ('field:enum skb_drop_reason reason; offset:36; size:4; signed:0; '
           '{ 2, "NOT_SPECIFIED" }, { 17, "NETFILTER_DROP" }, { 6, "SOCKET_RCVBUFF" }')

    def test_kernel_symbols_and_cpu_totals(self):
        data = [0]*(2*drops.BINS)
        data[17], data[drops.BINS+17], data[2], data[256] = 4, 5, 2, 1
        with patch.object(drops, "read", return_value=self.fmt):
            with drops.trace(lambda name, reason_offset: nullcontext(lambda: data)) as sample:
                trace = sample()
        zero = dict(counts=dict.fromkeys(trace["counts"], 0))
        r = drops.report(dict(backlog=[1,2], trace=zero), dict(backlog=[3,5], trace=trace),
                         {"p/rx_missed_errors":11, "p/driver/rx_queue_1_drops":7,
                          "p/driver/rx_queue_1_packets":100, "p/tx_dropped":3})
        self.assertEqual(r["host_backlog"], 5)
        self.assertEqual(r["host_netfilter"], 9)
        self.assertEqual(r["host_socket_rcvbuff"], 0)
        self.assertEqual(r["host_unknown"], 3)
        self.assertEqual(r["nic_missed"], {"p/rx_missed_errors":11})
        self.assertEqual(r["rx_queue_drops"], {"p/driver/rx_queue_1_drops":7})

    def test_no_trace_or_reset(self):
        for invalid in ("", self.fmt.replace("36;", "44;"), self.fmt.replace("size:4", "size:2")):
            with self.assertRaises(OSError):
                drops.layout(invalid)
        with drops.trace(None, enabled=False) as sample:
            result = drops.report(dict(backlog=[100], trace=sample()), dict(backlog=[2], trace=sample()),
                                  {"0/stats/imissed":5, "0/xstats/rx_q0_dropped":6}, dpdk=True)
        self.assertIsNone(result["host_backlog"])
        self.assertIsNone(result["host_netfilter"])
        self.assertEqual(result["nic_missed"], {"0/stats/imissed":5})
        self.assertEqual(result["rx_queue_drops"], {"0/xstats/rx_q0_dropped":6})
        self.assertIn("n/a", drops.render(result))


class DoctorTests(unittest.TestCase):
    def test_required_and_optional(self):
        import pf_doctor
        with patch("pf_doctor.ctypes.util.find_library",return_value=None), patch("pf_doctor.command",return_value=None):
            report,code = pf_doctor.diagnose("dpdk")
            self.assertEqual(code,1)
            self.assertEqual(report["status"],"BLOCKED")
            with patch("pathlib.Path.is_file",return_value=True):
                report,code = pf_doctor.diagnose("monitor")
                self.assertEqual(code,0)
                self.assertEqual(report["status"],"REVIEW")

class TraceLifecycle(unittest.TestCase):
    def test_permission_and_cleanup(self):
        from contextlib import contextmanager
        events=[]
        @contextmanager
        def stub(*args,**kwargs):
            try:
                yield lambda: [0]*drops.BINS
            finally:
                events.append("closed")
        with patch.object(drops,"read",return_value=DropTests.fmt):
            with drops.trace(stub) as sample:
                self.assertIn("counts",sample())
            self.assertEqual(events,["closed"])
            with drops.trace(unittest.mock.Mock(side_effect=PermissionError("denied"))) as sample:
                self.assertIn("denied",sample()["unavailable"])
            for offset in [20,24,28,36]:
                self.assertEqual(drops.layout(DropTests.fmt.replace("36;",f"{offset};"))[0],offset)
