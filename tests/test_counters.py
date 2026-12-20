import unittest
from pathlib import Path

from packetforge import counters, drops

FIXTURES = Path(__file__).parent / "fixtures"


def fixture(name):
    return (FIXTURES / name).read_text()


def drivers():
    """{driver: ethtool -S text} from ethtool-other-drivers.txt."""
    out, name = {}, None
    for line in fixture("ethtool-other-drivers.txt").splitlines():
        if line.startswith("== "):
            name = line[3:].split()[0]
            out[name] = ""
        elif name and not line.startswith("#"):
            out[name] += line + "\n"
    return out


class ProcFiles(unittest.TestCase):
    def test_stat(self):
        cpus = counters.parse_stat(fixture("proc_stat"))
        self.assertEqual(sorted(cpus), ["0", "1", "2", "3"])
        total, idle, irq, soft = cpus["2"]
        self.assertGreater(total, idle)
        self.assertGreater(soft, 0)

    def test_softirqs(self):
        net_rx = counters.parse_softirqs(fixture("softirqs"))
        self.assertEqual(sorted(net_rx), ["0", "1", "2", "3"])
        self.assertTrue(all(isinstance(v, int) for v in net_rx.values()))

    def test_softnet_uses_cpu_column(self):
        # Rows for CPUs 0 and 2 only (CPU 1 offline): column 12 names the CPU.
        rows = ["00000010 00000002 00000003 " + "00000000 " * 9 + "00000000 00000000",
                "00000020 00000004 00000005 " + "00000000 " * 9 + "00000002 00000000"]
        self.assertEqual(counters.parse_softnet("\n".join(rows)), {"0": (2, 3), "2": (4, 5)})
        self.assertEqual(sorted(counters.parse_softnet(fixture("softnet_stat"))), ["0", "1", "2", "3"])

    def test_interrupts_match_queue_irqs_only(self):
        text = fixture("interrupts")
        irqs = counters.parse_interrupts(text, ["virtio9"])
        self.assertTrue(any("virtio9-input.0" in k for k in irqs))
        # virtio9 must not match virtio90 or the PCI chip column of another device
        self.assertFalse(any("virtio0" in k for k in irqs))
        line = " 99:  1  2  PCI-MSIX-0000:00:04.0  0-edge  gve-ntfy-blk0@pci:0000:00:04.0\n"
        irqs = counters.parse_interrupts("    CPU0 CPU1\n" + line, ["0000:00:04.0"])
        self.assertEqual(irqs, {"99:gve-ntfy-blk0@pci:0000:00:04.0": {"0": 1, "1": 2}})


class Ethtool(unittest.TestCase):
    def kinds(self, driver):
        stats = counters.parse_ethtool(drivers()[driver])
        return {k: counters.queue_key(k) for k in stats}

    def test_queue_names_per_driver(self):
        expect = {
            "mlx5": {"rx0_packets": ("rx", 0, "packets"), "rx1_bytes": ("rx", 1, "bytes"),
                     "rx0_xdp_drop": ("rx", 0, "drops"), "rx_packets": None},
            "ena": {"queue_1_rx_cnt": ("rx", 1, "packets"), "queue_0_tx_cnt": ("tx", 0, "packets"),
                    "bw_in_allowance_exceeded": None},
            "gve": {"rx_bytes[1]": ("rx", 1, "bytes"), "rx_dropped_pkt[0]": ("rx", 0, "drops"),
                    "rx_no_buffers_posted[1]": ("rx", 1, "drops"), "rx_completed_desc[0]": ("rx", 0, None),
                    "rx_packets": None},
            "i40e": {"rx-1.packets": ("rx", 1, "packets"), "port.rx_dropped": None},
            "virtio_net": {"rx_queue_0_drops": ("rx", 0, "drops"), "tx_queue_0_packets": ("tx", 0, "packets")},
            "bnxt": {"[1]: rx_ucast_packets": ("rx", 1, "packets"), "rx_total_discard_pkts": None},
        }
        for driver, cases in expect.items():
            found = self.kinds(driver)
            for name, key in cases.items():
                self.assertEqual(found[name], key, f"{driver} {name}")

    def test_current_virtio(self):
        found = counters.parse_ethtool(fixture("ethtool-virtio_net"))
        self.assertEqual(counters.queue_key("rx0_drops"), ("rx", 0, "drops"))
        self.assertIn("rx0_kicks", found)

    def test_drop_names(self):
        for name in ("rx_out_of_buffer", "bw_in_allowance_exceeded", "rx_total_discard_pkts",
                     "port.rx_dropped", "rx_missed_errors"):
            self.assertTrue(counters.DROP_NAME.search(name), name)
        for name in ("rx_packets", "rx_bytes", "tx_kicks", "rx_csum_good"):
            self.assertFalse(counters.DROP_NAME.search(name), name)


class DropReasons(unittest.TestCase):
    def test_layout_from_kernel_format(self):
        offset, names = drops.layout(fixture("kfree_skb.format"))
        self.assertEqual(offset, 36)
        self.assertEqual(names[12], "NETFILTER_DROP")

    def test_unsupported_format(self):
        with self.assertRaises(OSError):
            drops.layout("field:void * skbaddr; offset:8; size:8;")

    def test_per_cpu_histogram(self):
        names = {1: "CONSUMED", 12: "NETFILTER_DROP"}
        raw = [0] * (drops.BINS * 2)
        raw[12] = 3                  # cpu 0
        raw[drops.BINS + 12] = 4     # cpu 1
        raw[1] = 100                 # consumed: not a drop
        raw[drops.BINS - 1] = 2      # codes above 255
        counts = drops.name_counts(raw, names)
        self.assertEqual(counts["NETFILTER_DROP"], 7)
        self.assertEqual(counts["OTHER"], 2)
        self.assertNotIn("CONSUMED", counts)


if __name__ == "__main__":
    unittest.main()
