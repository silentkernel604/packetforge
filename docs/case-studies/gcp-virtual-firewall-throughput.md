# When ping worked but file transfers crawled

I deployed a Linux-based virtual firewall from a major vendor on Google Cloud Platform (GCP). A test VM behind the firewall could ping internet hosts successfully. Large uploads and downloads through the same firewall were much slower than I expected.

```text
Test VM in GCP  <──>  Virtual firewall in GCP  <──>  Internet
```

The firewall appeared to be limiting throughput. The vendor couldn't identify the cause during the initial investigation. A successful ping told me that small ICMP packets could make the round trip. I still needed to understand how the path behaved during a sustained TCP transfer.

That gap led me to build [PacketForge](../../README.md). I wanted to line up throughput measurements with what the machine was doing during the transfer.

## How I would investigate it today

These are proposed checks for a controlled lab. The original incident has no confirmed root cause documented here.

| Question | What I would compare |
| --- | --- |
| Where does throughput change? | Use the same endpoints and transfer direction over two approved lab paths, one through the firewall and one baseline. Record route, VM type and bandwidth limits for each. |
| Does the slowdown depend on direction or flow count? | Repeat single-stream and parallel TCP transfers in each direction. Compare receiver goodput and sender retransmissions where available. |
| Is packet processing concentrated on one core? | Align per-core CPU activity with interrupt and receive queue deltas. A low host average can hide a busy core. |
| Does packet size matter? | Check path MTU and TCP MSS separately. In a dedicated Ethernet lab, compare fixed frame sizes and a mixed workload. |
| Where do drops first appear? | Compare endpoint delivery with interface and driver counters over the same interval. Avoid adding counters that may describe the same loss. |

## Try the measurements

Start with the [benchmark guide](../../benchmarks/README.md) and [dashboard setup](../../dashboard/README.md). Run the controller on a Linux device you administer, with test endpoints on opposite sides. Save the trial JSON together with its per-second hardware timeline so you can revisit the interval when throughput changed.

On a managed appliance, use vendor-supported counters and cloud metrics. PacketForge can observe a Linux lab host directly. Its host counters describe that machine, so running it on a client alone cannot tell you how busy the firewall’s CPUs were.
