# Security

Report security problems privately through [GitHub private reporting](https://github.com/silentkernel604/packetforge/security/advisories/new), not in public issues.

PacketForge only reads counters. It changes no interface, firewall or sysctl setting. As root it loads one BPF program on the `skb:kfree_skb` tracepoint, which counts drop reasons and copies no packet data; it is removed when PacketForge exits.

`packetforge run` executes the command you give it, with PacketForge's privileges. Saved runs include `packetforge inspect` output (hardware, interface names, IRQ layout, cloud region and instance type): review it before sharing.
