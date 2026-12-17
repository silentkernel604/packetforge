# Where Linux counts packets

[Architecture](architecture.md) · [eBPF](ebpf.md) · [XDP](xdp.md)

A network card places incoming data into buffers. The driver processes them and can invoke native XDP before creating a socket buffer (skb). Linux then processes headers, applies networking policies and selects a local socket or forwarding path.

For a local delivery, a simplified path looks like this.

```text
NIC → driver → native XDP → skb → IP processing → transport → socket
```

Generic XDP runs after skb creation. Packet sockets can observe incoming and outgoing traffic at the link layer. Hardware offloads and kernel aggregation can change the number and size of packets seen at different stages.

When investigating a discrepancy, first compare the same interface, direction and time window. Device drops, XDP firewall drops and application losses have different scopes. Adding those counts together can double-count losses. PacketForge reads interface drops from sysfs. The [drop monitor](inspect-and-drops.md) also reads host backlog counters and traces kernel skb drop reasons.
