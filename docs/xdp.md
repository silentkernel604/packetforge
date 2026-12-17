# What is XDP?

[PacketForge](../README.md) · [Previous guide · eBPF](ebpf.md)

## In plain English

**XDP stands for eXpress Data Path.** It gives Linux a place to run a small program as a network interface receives a packet. On a supported driver, this happens before Linux does much of the work needed to deliver that packet to an application.

Imagine a delivery depot counting parcels at the unloading dock. Staff can record each parcel's size and category before it enters the sorting system. A parcel counted at the dock might still fail delivery later.

That distinction matters when diagnosing a network problem. PacketForge can show that traffic reached the receiving interface. To establish whether a particular application received it, you also need evidence from later in the system.

**[eBPF](ebpf.md) is the technology that runs the program. XDP is the receive point where this program runs.** Both PacketForge commands use eBPF. Choose `xdp` to inspect incoming frames and `monitor` to compare incoming and outgoing traffic.

## Technical walkthrough

### Where XDP runs

A network interface card (NIC) receives an Ethernet frame. Its driver makes the frame available to Linux. Linux normally builds a socket buffer, or `skb`, to track the data and metadata as the packet moves through the network stack.

```text
Simplified local delivery

Ordinary receive path
NIC → driver → skb → network stack → socket → application

Native XDP with PacketForge
NIC → driver → XDP → XDP_PASS → skb → network stack → socket → application
                │
                └─ update counters → dashboard
```

| Mode | Execution point | Practical consequence |
| --- | --- | --- |
| Native / driver | In a supporting driver before normal skb creation | Sees frames early. Passing them still incurs later stack processing. |
| Generic / skb | In Linux after skb creation | Works on more devices, with less opportunity to avoid processing costs. |
| Hardware offload | On a compatible NIC | Hardware limits the supported instructions and maps. PacketForge does not request this mode. |

PacketForge uses libbpf's default XDP attachment mode. To check what Linux selected, run `ip -details link show dev eth0` in another terminal while the analyzer is active. The command name alone cannot confirm native mode.

### What the program can return

| Action | Effect on the current frame |
| --- | --- |
| `XDP_PASS` | Continue through the normal receive path. PacketForge always chooses this action. |
| `XDP_DROP` | Discard the frame. |
| `XDP_TX` | Transmit the frame back through the receiving interface. |
| `XDP_REDIRECT` | Send the frame to a target selected by a redirect helper, such as another interface or an AF_XDP socket. |
| `XDP_ABORTED` | Discard the frame and signal an exceptional condition for tracing. |

### Follow one frame through PacketForge

Consider a 100-byte Ethernet frame with a single visible VLAN tag, an IPv6 header and UDP data.

1. In [packet_counter.bpf.c](../xdp/packet_counter.bpf.c), `analyze()` reads the packet boundaries from `struct xdp_md`. The pointer `data_end` marks the first byte beyond the accessible region.
2. The parser checks that the 14-byte Ethernet header fits before reading its EtherType. A value of `0x8100` identifies a VLAN tag. The parser checks four more bytes and reads the inner EtherType.
3. The inner value `0x86DD` identifies IPv6. After checking the 40-byte base header and version, the parser reads Next Header. A value of 17 identifies UDP.
4. The current CPU adds 100 bytes and records one observation in each of four categories — IPv6, UDP, single tag and 65–128 bytes. **These four observations describe one frame.** Adding across charts would count it four times.
5. The program returns `XDP_PASS`, including when a header is truncated or a map lookup fails.

### Read a sample

After [installation](../README.md#quick-start), choose an Ethernet interface with XDP support and permission to attach a program.

```sh
sudo packetforge xdp -i eth0 --interval 2 --once
```

If the counters increase by 20,000 frames and 15,000,000 bytes over exactly two seconds, the [dashboard](../cmd/packetforge/packetforge.py) reports **10,000 packets/s**, **7,500,000 bytes/s** and **60 Mbps**. On a 1 Gbps link, estimated receive utilization is **6%**. This estimate excludes physical wire overhead.

### What the counters can miss

- A NIC may strip VLAN tags before XDP sees them. PacketForge counts up to two visible tags per frame and groups by tag depth, not VLAN ID.
- IPv6 extension headers can hide the final transport protocol. Such frames count as IPv6 and appear under Other in the protocol chart.
- Frames lost before the hook are invisible to XDP. A frame passed at XDP may still be dropped later.
- The analyzer uses one link per invocation. It leaves an existing XDP program in place if attachment conflicts. Exiting releases PacketForge's link.

## Further reading

- [Linux kernel documentation on XDP program metadata](https://docs.kernel.org/networking/xdp-rx-metadata.html)
- [Linux kernel documentation on XDP redirects](https://docs.kernel.org/bpf/redirect.html)
- [XDP program type and return codes](https://docs.ebpf.io/linux/program-type/BPF_PROG_TYPE_XDP/)

## Two-port forwarding

The [forwarding program](../xdp/forwarder.bpf.c) connects two lab Ethernet interfaces for the lifetime of an XDP benchmark. It sends each frame unchanged to the other interface with `bpf_redirect`. The [loader](../benchmarks/forwarding.py) acquires both BPF links before enabling the pair. It holds temporary promiscuous packet socket memberships to receive frames addressed to the far peer. Cleanup disables the pair and releases those memberships and links.

This path bypasses normal host delivery and may bypass host firewall rules. Use only isolated, loop-free links with matching MTUs and separate management access. There is no MAC learning, routing or loop prevention. Drivers must support XDP redirection. The program uses the kernel's default attachment mode. Mode 1 is native and mode 2 is generic.

A redirect decision alone does not prove delivery. The [benchmark checks](../benchmarks/README.md#xdp-acceptance-checks) also require successful peer reception.

### Test on a disposable Linux lab host

Build with `make` and run `make test-benchmarks` for the unprivileged checks. With the objects built, run `sudo make test-xdp-pair` on a Linux host with veth, iproute2, util-linux, libbpf and permission to create a network namespace and load BPF.

```text
peer0 ←→ dut0  [ XDP redirect ]  dut1 ←→ peer1
```

The [integration test](../tests/xdp_pair.py) creates two virtual Ethernet pairs in a new network namespace. It checks that the loader refuses an occupied hook, sends distinct Ethernet frames both ways, checks the exact bytes at each opposite peer, verifies redirect counts and confirms cleanup. No physical ports are used.
