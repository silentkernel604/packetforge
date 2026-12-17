# GCP guest routing checks

Only on approved disposable VMs, map addresses with `ip -br -4 addr` and inspect `ip rule`, `ip route show table all` and `ip -details link`. Retain a management console. Use actual device names and subnet gateway addresses. Multiple NICs require explicit guest routes even when VPC routes exist. Leave management defaults intact.

The example assumes ens4 for management, ens5 for the first test network and ens6 for the second. Confirm all addresses first. Inspect existing routes before adding missing ones. Never overwrite an existing route. These examples assume GCP /32 guest addresses and on-link .1 gateways.

```sh
# Client
sudo ip route add 10.82.0.30/32 via 10.81.0.1 dev ens5 onlink src 10.81.0.10
sudo ip route add 10.83.0.30/32 via 10.83.0.1 dev ens6 onlink src 10.83.0.10

# Server
sudo ip route add 10.81.0.10/32 via 10.82.0.1 dev ens5 onlink src 10.82.0.30
sudo ip route add 10.83.0.10/32 via 10.83.0.1 dev ens6 onlink src 10.83.0.30

# DUT
sudo ip route add 10.81.0.10/32 via 10.81.0.1 dev ens5 onlink
sudo ip route add 10.82.0.30/32 via 10.82.0.1 dev ens6 onlink
sysctl net.ipv4.ip_forward
# Only after recording the initial value and reviewing guest policy
sudo sysctl -w net.ipv4.ip_forward=1
ip route get 10.82.0.30 from 10.81.0.10 iif ens5
ip route get 10.81.0.10 from 10.82.0.30 iif ens6
```

Expect ens6 then ens5 for DUT egress. On both endpoints verify `ip route get PEER from LOCAL_TEST_IP` for each path. Check management SSH selection separately. Inspect guest forwarding policy, reverse path filtering, MTU and any policy routing conflicts. Stop if forwarding would need an unreviewed security change. Keep original source addresses without NAT. Use `iperf3 -s -B 10.83.0.30` for the baseline and `iperf3 -s -B 10.82.0.30` for routed trials on the server. Stop each listener when done.

For acceptance, first show the routed connection fails with DUT forwarding disabled while the direct network works. Enable forwarding on this isolated DUT, confirm delivery and inspect both ports for the specific endpoint pair. Save route lookups, guest counters and filtered capture summaries. The runner rechecks DUT routes before and after traffic. Aggregate counters alone cannot exclude a bypass. Restore recorded settings and remove only routes added for this lab, or tear down the entire disposable project deployment.
