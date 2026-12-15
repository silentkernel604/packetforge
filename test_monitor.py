import unittest
from packetforge import render, delta


class MonitorTests(unittest.TestCase):
    def test_interval(self):
        start = (10, [0]*6, (10, 200), [0]*20)
        data = [3, 0, 0, 0, 3, 0, 0, 0, 0, 0] + [0, 1, 0, 0, 0, 1, 0, 0, 0, 0]
        end = (12, [250000000, 2, 2000, 4, 6, 3], (20, 300), data)
        shown = render("eth0", 10**10, start, end)
        for part in ("1.00 Gbps", "125,000,000", "1,000", "10.00%", "9   (RX 6 / TX 3)",
                     "SOFTIRQ HOST   10.00%", "CPU 1", "75.0%", "25.0%"):
            self.assertIn(part, shown)

    def test_idle(self):
        empty = ([0]*6, (0, 0), [0]*10)
        shown = render("lo", 0, (0, *empty), (1, *empty))
        self.assertIn("unknown", shown)
        self.assertIn("1 CPUs with zero", shown)

    def test_reset(self):
        self.assertEqual(delta([20, 10], [1, 12]), [0, 2])

    def test_xdp(self):
        from packetforge import render_xdp
        cpu = [1, 0, 0, 0, 1, 0, 0, 0, 0, 0, 1, 0, 0, 0, 1, 0, 64]
        start = (1, [], [], [0]*34)
        end = (3, [], [], cpu*2)
        output = render_xdp("eth0", 1024, start, end)
        for part in ("1 pps", "64 B/s", "50.00%", "512.00 bps", "IPv4", "Single"):
            self.assertIn(part, output)
