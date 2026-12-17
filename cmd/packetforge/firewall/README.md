# PacketForge XDP lab firewall

A Go controller loads an embedded eBPF program on one Linux receive interface. The filter makes a fresh allow or deny decision for each frame, without tracking connections. It never modifies outbound traffic.

**Use a dedicated, isolated lab interface with local console access.** Rules apply to existing sessions too. The example blocks UDP, including DNS and DHCP. Avoid the interface you use to manage the host. The firewall and the PacketForge XDP analyzer need separate interfaces or separate runs.

## Build and validate

Use Linux with XDP BPF link support, Go 1.25 or newer (use the current patched stable toolchain), Make, a C compiler, Clang with the BPF target, Linux headers and libbpf development headers. From the repository root:

```sh
cd cmd/packetforge/firewall
make test
./packetforge-fw -check -config lab.rules
```

The build embeds the compiled object in the binary. The rules file stays separate. Validation requires no privileges. To exercise kernel verdicts and counters with synthetic packets on a BPF-capable lab host, build and run the optional test without attaching to an interface.

```sh
go test -c -o ./packetforge-fw.test
sudo env PF_TEST_KERNEL=1 ./packetforge-fw.test -test.run '^TestKernel$'
```

## Run and reload

Replace lab0 with your isolated Ethernet interface. Native driver mode is the default. Add `-generic` to request generic XDP. Attachment fails if the selected hook is occupied.

```sh
sudo install -D -m 0600 lab.rules /etc/packetforge/lab.rules
sudo ./packetforge-fw -interface lab0 -config /etc/packetforge/lab.rules
```

The install command replaces the destination file. Run it only for initial setup. The process prints its PID. From a second terminal, edit and validate the saved rules, then signal that PID (1234 is an example).

```sh
sudoedit /etc/packetforge/lab.rules
sudo ./packetforge-fw -check -config /etc/packetforge/lab.rules && sudo kill -HUP 1234
```

The controller compiles the file into a fixed lookup table and replaces one BPF hash entry atomically. A failed read, invalid rule or failed update leaves the active policy in place. Correct a rejected file before restarting. A restart always reads the saved file.

Every five seconds the controller sums per-CPU packet counters for each rule and the default. The report includes total allowed and dropped packets since the last successful load. Reloads start a new counter generation. Drops count only this program's deny decisions.

Ctrl+C or SIGTERM prints a final report and detaches. The kernel releases the unpinned link if the process exits unexpectedly. **Enforcement ends when the process exits.** Rules persist on disk. Automatic startup and counter persistence are outside this example.

## Rule reference

Use one lowercase directive per line. A hash sign starts a comment. Exactly one default is mandatory. Rules are evaluated in file order with the first match winning. The default applies only to unmatched frames regardless of its position. Fully shadowed or unknown selectors are rejected.

```text
default deny
allow arp
allow icmp6
allow tcp4
deny udp
```

This example allows ARP, ICMPv6 and IPv4 TCP. The explicit UDP denial gives UDP its own hit counter. All remaining frames increment the default deny counter.

| Selector after allow or deny | Matches |
| --- | --- |
| tcp, udp, icmp | Both IP families, including ICMPv6 for icmp |
| tcp4, udp4, icmp4, tcp6, udp6, icmp6 | One family and protocol |
| ipv4, ipv6 | All recognized packets of that family |
| other4, other6 | Other IP protocol or base next-header values |
| arp, nonip | ARP or remaining non-IP EtherTypes, respectively |
| invalid | Short Ethernet or VLAN headers, unsupported tag depth or invalid IP base header checks |

## Scope

The parser handles Ethernet and up to two visible VLAN tags. It uses the IPv4 protocol and IPv6 base next-header fields. IPv6 extension chains count as other6, so a protocol denial alone does not cover traffic carried through extension headers. Unmatched other6 and invalid frames follow the default. Use an explicit allowlist with default deny for restrictive lab tests.

There is no port, address, connection-state, checksum or full packet validation. The program does not inspect encapsulated inner traffic. A packet allowed at XDP still passes through the rest of Linux networking.
