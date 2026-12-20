import unittest
from pathlib import Path

from packetforge import iperf, report
from packetforge.interval import sample

FIXTURES = Path(__file__).parent / "fixtures"


def snap(t, rx_bytes, ethtool=None, cpu=None, net_rx=None, softnet=None, reasons=None, irqs=None):
    return dict(
        time=t,
        ifaces={"eth0": dict(stats=dict(rx_bytes=rx_bytes, tx_bytes=0, rx_packets=rx_bytes // 1000,
                                        tx_packets=0, rx_dropped=0), ethtool=ethtool or {})},
        cpu=cpu or {"0": (100 * t, 100 * t, 0, 0), "1": (100 * t, 100 * t, 0, 0)},
        net_rx=net_rx or {}, softnet=softnet or {}, irqs={"eth0": irqs or {}},
        conntrack=None, reasons=reasons)


class Interval(unittest.TestCase):
    def test_rates_queues_and_drops(self):
        a = snap(10.0, 0, ethtool={"rx0_packets": 0, "rx1_packets": 0, "rx0_drops": 0, "rx_out_of_buffer": 5},
                 cpu={"0": (1000, 900, 0, 0)}, net_rx={"0": 10}, softnet={"0": (0, 0)},
                 reasons={"NETFILTER_DROP": 1, "NO_SOCKET": 4})
        b = snap(12.0, 250_000_000, ethtool={"rx0_packets": 900, "rx1_packets": 100, "rx0_drops": 3,
                                             "rx_out_of_buffer": 7},
                 cpu={"0": (1200, 920, 10, 90)}, net_rx={"0": 2010}, softnet={"0": (1, 6)},
                 reasons={"NETFILTER_DROP": 9, "NO_SOCKET": 4})
        s = sample(a, b, origin=8.0)
        self.assertEqual((s["t"], s["dt"]), (4.0, 2.0))
        eth = s["ifaces"]["eth0"]
        self.assertEqual(eth["rx_bps"], 1e9)
        self.assertEqual(eth["queues"]["rx"]["0"], {"packets_per_s": 450.0, "drops": 3})
        self.assertAlmostEqual(eth["queue_skew"], 1.8)
        self.assertEqual(eth["drops"], {"ethtool:rx_out_of_buffer": 2, "queue:rx-0": 3})
        self.assertEqual(s["cpus"]["0"], dict(busy=90.0, softirq=45.0, irq=5.0, net_rx_per_s=1000.0,
                                              backlog_drops=1, squeezed=6))
        self.assertEqual(s["drop_reasons"], {"NETFILTER_DROP": 8})

    def test_counter_reset_is_ignored(self):
        s = sample(snap(0.0, 5000), snap(1.0, 100), origin=0.0)
        self.assertEqual(s["ifaces"]["eth0"]["rx_bps"], 0)

    def test_no_tracer(self):
        self.assertIsNone(sample(snap(0.0, 0), snap(1.0, 0), 0.0)["drop_reasons"])

    def test_bytes_skew_when_no_packet_counters(self):
        # gVNIC counts bytes, not packets, per queue.
        a = snap(0.0, 0, ethtool={"rx_bytes[0]": 0, "rx_bytes[1]": 0})
        b = snap(1.0, 0, ethtool={"rx_bytes[0]": 900, "rx_bytes[1]": 100})
        self.assertAlmostEqual(sample(a, b, 0.0)["ifaces"]["eth0"]["queue_skew"], 1.8)


class Iperf(unittest.TestCase):
    def lines(self, name):
        return (FIXTURES / name).read_text().splitlines(keepends=True)

    def test_json_end_anchors_on_arrival(self):
        lines = self.lines("iperf3-P2.json")
        intervals, total = iperf.parse(lines, [7.5] * len(lines), end_time=7.5)
        self.assertEqual(len(intervals), 3)
        self.assertAlmostEqual(intervals[-1]["end"], 7.5)
        self.assertAlmostEqual(intervals[0]["start"], 7.5 - intervals[-1]["end"] + intervals[0]["start"])
        self.assertGreater(intervals[0]["bps"], 1e9)
        self.assertGreater(intervals[0]["retransmits"], 0)
        self.assertGreater(total["received_bps"], 1e9)

    def test_json_stream_uses_arrival_times(self):
        lines = self.lines("iperf3-P2.jsonstream")
        arrivals = [0.2, 1.2, 2.2, 3.2, 3.3]
        intervals, total = iperf.parse(lines, arrivals, end_time=None)
        self.assertEqual([round(i["end"], 1) for i in intervals], [1.2, 2.2, 3.2])
        self.assertIsNotNone(total)

    def test_bidir_adds_both_directions(self):
        lines = self.lines("iperf3-bidir.json")
        intervals, total = iperf.parse(lines, [3.0] * len(lines), 3.0)
        import json
        doc = json.loads("".join(lines))
        first = doc["intervals"][0]
        self.assertAlmostEqual(intervals[0]["bps"], first["sum"]["bits_per_second"] +
                               first["sum_bidir_reverse"]["bits_per_second"])
        end = doc["end"]
        self.assertEqual(total["retransmits"], end["sum_sent"]["retransmits"] +
                         end["sum_sent_bidir_reverse"].get("retransmits", 0))

    def test_plain_text_is_not_iperf(self):
        self.assertEqual(iperf.parse(["[  5]   0.00-1.00 sec  1 GBytes\n"], [1.0], 1.0), ([], None))

    def test_merge_by_overlap(self):
        samples = [dict(t=1.0, dt=1.0), dict(t=2.0, dt=1.0), dict(t=3.0, dt=1.0)]
        iperf.merge(samples, [dict(start=1.1, end=2.1, bps=5.0, retransmits=1)])
        self.assertNotIn("transfer", samples[0])
        self.assertEqual(samples[1]["transfer"], dict(bps=5.0, retransmits=1))
        self.assertNotIn("transfer", samples[2])


def row(t, bps, cpus, drops=None, skew=None, irqs=None, reasons=None):
    return dict(t=t, dt=1.0, transfer=dict(bps=bps, retransmits=0),
                ifaces={"eth0": dict(rx_bps=bps, tx_bps=0, rx_pps=0, tx_pps=0, drops=drops or {},
                                     queues=None, queue_skew=skew)},
                irqs={"eth0": irqs or {}}, cpus=cpus, drop_reasons=reasons, conntrack=None)


def idle(n=4):
    return {str(c): dict(busy=5.0, softirq=1.0, irq=0.0, net_rx_per_s=10.0, squeezed=0, backlog_drops=0)
            for c in range(n)}


class Findings(unittest.TestCase):
    def test_single_core_bottleneck(self):
        rows = []
        for t in range(1, 9):
            cpus = idle()
            cpus["2"] = dict(busy=99.0, softirq=80.0, irq=2.0, net_rx_per_s=50000.0, squeezed=40, backlog_drops=0)
            rows.append(row(t, 9e8, cpus, irqs={"52:virtio9-input.0": {"2": 30000.0}}))
        text = "\n".join(report.findings(rows))
        self.assertIn("cpu2 was at least 90% busy in 8 of 8 samples, on average 80% of its time in softirq", text)
        self.assertIn("cpu2 ran 100% of receive softirqs", text)
        self.assertIn("100% of its queue interrupts went to cpu2", text)
        self.assertIn("Softirq ran out of budget", text)
        self.assertIn("No drop counter moved.", text)

    def test_dip_and_drops(self):
        rows = [row(t, 1e9, idle()) for t in range(1, 8)]
        rows[3] = row(4, 2e8, idle(), drops={"ethtool:bw_in_allowance_exceeded": 120},
                      reasons={"NETFILTER_DROP": 3})
        text = "\n".join(report.findings(rows))
        self.assertIn("fell below half the median in 1 samples (t = 4s)", text)
        self.assertIn("eth0 ethtool:bw_in_allowance_exceeded", text)
        self.assertIn("1 of them in low-throughput samples", text)
        self.assertIn("kernel NETFILTER_DROP", text)

    def test_uneven_queues(self):
        rows = [row(t, 1e9, idle(), skew=3.5) for t in range(1, 5)]
        self.assertIn("busiest queue at 3.5x the mean", "\n".join(report.findings(rows)))

    def test_rendering_does_not_fail(self):
        s = row(1, 1e9, idle(), drops={"rx_dropped": 2}, irqs={"52:virtio9-input.0": {"1": 10.0}})
        s["ifaces"]["eth0"]["queues"] = {"rx": {"0": {"packets_per_s": 10.0}, "1": {"packets_per_s": 30.0}}}
        self.assertIn("RX QUEUES eth0", report.screen(s))
        self.assertIn("eth0 rx_dropped=2", report.line(s))
        self.assertIn("WHERE THROUGHPUT WENT", report.summary([s], {"received_bps": 1e9, "retransmits": 5}))


if __name__ == "__main__":
    unittest.main()
