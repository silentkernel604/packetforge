# What is eBPF?

[PacketForge](../README.md) · [Next guide · XDP](xdp.md)

## In plain English

Imagine you want to know how many trucks cross a bridge each minute. A counter at the bridge can tally each truck as it passes. Once a minute, you read the total. You don't need a photo of every vehicle.

**eBPF lets Linux run a small program where an event happens.** The kernel, the part of Linux that manages hardware and running programs, checks the program before allowing it to run. You can add the counter while the machine is running, without rebuilding Linux or restarting the applications you want to observe.

In PacketForge, a packet passing a particular point is the event. The program checks a few headers and updates counters. The dashboard periodically reads those counters. Even if a million packets arrive in one second, Python can still refresh just once that second.

The name comes from *extended Berkeley Packet Filter*. Networking is only one use. With different event sources, eBPF programs can also measure how long disk requests take or how long a task waits for a CPU.

## Technical walkthrough

### From source code to live counters

```text
Build       C source → Clang → BPF instructions in an ELF object
                                      │
Load        Python → libbpf → Linux verifier → accepted program
                                                      │
Attach                                      chosen event hook
                                                      │
Run         event → program runs → updates a per-CPU map
                                                      │
Read        dashboard ← interval calculation ← map lookup
```

A **hook** is a place where Linux can invoke a program. A **map** is a kernel-managed data structure that can outlive a single invocation. Together they answer two questions. When should the code run? What should it remember?

1. **Build.** The [Makefile](../Makefile) runs Clang with `-target bpf`. The object contains instructions, map definitions and metadata. It needs a loader to run.
2. **Load.** The [Python loader](../cmd/packetforge/packetforge.py) calls libbpf. It opens the object, creates maps and asks Linux to load the program through the BPF system call.
3. **Verify.** The kernel checks paths through the program, tracking pointer types, memory bounds and permitted helper calls. On supported systems a just-in-time compiler translates accepted instructions into native machine code. Verification does not establish that a counter measures the intended thing.
4. **Attach.** The program type determines its input and the meaning of its return value. PacketForge uses a socket filter for `monitor` and the [XDP receive hook](xdp.md) for `xdp`.
5. **Measure.** A separate set of counters for each CPU reduces contention. Python reads all CPU values for map key zero and subtracts the previous sample. PacketForge does not pin its objects, so closing the last references releases them.

### Follow a UDP packet

In [packet_monitor.bpf.c](../ebpf/packet_monitor.bpf.c), `observe()` receives a socket buffer context called `__sk_buff`. The helper `bpf_skb_load_bytes` reads selected header bytes. For a 100-byte IPv4 packet observation with protocol number 17, the current CPU increments both the UDP counter and the 65–128 byte bin.

The socket filter returns zero. This keeps the observer's copy out of its socket queue. The original traffic continues normally. **Return values depend on the hook.** The XDP program explicitly returns `XDP_PASS` to continue processing.

### Read a sample

After [installing PacketForge](../README.md#quick-start), replace `eth0` with your interface.

```sh
sudo packetforge monitor -i eth0 --interval 2 --once
```

Suppose CPU 0 records 600 new UDP observations and CPU 1 records 400 over exactly two seconds. Together they observed **500 UDP packets per second**. If there were 2,000 total packet observations, the UDP bar reads **50%**. CPU share describes packet counts, not CPU time.

| Display in monitor mode | Source |
| --- | --- |
| Protocol, size and CPU shares | eBPF socket filter, both directions combined |
| RX and TX rates, interface drops and speed | Linux interface statistics in sysfs |
| SoftIRQ percentage | Host-wide CPU accounting in `/proc/stat` |

The socket and device can see different packet counts because Linux may combine or split packets between measurement points. If permission to load BPF is unavailable, `packetforge monitor -i eth0 --stats-only` still shows the last two rows.

## Further reading

- [Linux kernel documentation on the verifier](https://docs.kernel.org/bpf/verifier.html)
- [Linux kernel documentation on array and per-CPU array maps](https://docs.kernel.org/bpf/map_array.html)
- [libbpf overview](https://docs.kernel.org/bpf/libbpf/libbpf_overview.html)
