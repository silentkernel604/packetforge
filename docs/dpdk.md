# Data Plane Development Kit (DPDK)

DPDK is a set of libraries and drivers for processing packets in user space. A typical application polls network queues, handles batches of packet buffers and returns buffers to a memory pool. Polling can reduce waiting time at high traffic rates while keeping CPU cores busy even when traffic is light.

PacketForge currently uses Linux socket filters and XDP. The [DPDK directory](../dpdk/) reserves files for application startup, forwarding and statistics. No DPDK executable is built. The current tools require no DPDK installation or network driver changes.

See the [DPDK programmer’s guide](https://doc.dpdk.org/guides/prog_guide/) for details on memory pools, packet buffers and poll mode drivers.
