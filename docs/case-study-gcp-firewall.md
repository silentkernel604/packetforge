# When ping worked but file transfers crawled

I deployed a Linux-based virtual firewall from a major vendor on Google Cloud. A test VM behind it could ping internet hosts. Large uploads and downloads through the same firewall were much slower than I expected.

```text
Test VM  ◄──►  Virtual firewall  ◄──►  Internet
```

The firewall looked like the bottleneck, but neither the vendor nor I could explain it at first. Ping only told me that small packets made the round trip. I needed to see what the firewall was doing during a sustained TCP transfer: was one core saturated, was traffic piling onto one receive queue, and where were packets dropped? That is what PacketForge is for.

The vendor's appliance doesn't let me run my own tools on it, so the investigation is reproduced with a Linux firewall I control.

## Reproducing it

Three VMs in one GCP region:

```text
client (10.0.1.10) ── nic0 [ Linux firewall ] nic1 ── server (10.0.2.10)
```

- **Firewall:** a Linux VM with two gVNIC interfaces, IP forwarding on (`--can-ip-forward`), and an nftables ruleset with connection tracking, as a stateful firewall would have.
- **Routes:** each side's VPC routes the other subnet through the firewall.
- **Server:** `iperf3 -s`.

On the firewall:

```sh
packetforge inspect -o firewall.json      # machine type, queues, IRQ affinity, sysctls
sudo packetforge run -i ens4 -i ens5 -o one-flow.json -- \
  ssh client iperf3 -c 10.0.2.10 -t 30 -J
sudo packetforge run -i ens4 -i ens5 -o eight-flows.json -- \
  ssh client iperf3 -c 10.0.2.10 -t 30 -P 8 -J
```

Then repeat each with `-R` (server to client), and with the firewall's queue count reduced (`ethtool -L ens4 combined 1`) to see the single-queue case.

What each outcome would mean:

| If the run shows | Then |
| --- | --- |
| One core at ~100% softirq, others idle, one flow | The flow is pinned to one queue and core. More flows should scale; one flow can't go faster through this box. |
| Same with eight flows | RSS isn't spreading them (check queue count, hash fields, IRQ affinity). |
| `NETFILTER_DROP` rising | The ruleset or conntrack is dropping packets. |
| Retransmits with no drop counter moving on the firewall | The loss is outside the firewall. |
| A flat ceiling, nothing saturated or dropping | A cloud bandwidth limit for the machine type. |

## Results

Pending: the first runs on GCP will be added here.
