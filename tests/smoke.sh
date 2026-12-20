#!/usr/bin/env bash
# End-to-end check, as root: a TCP transfer through a router namespace whose
# firewall drops 0.1% of forwarded packets. `packetforge run` on the router
# must see the transfer each second, the retransmits, and the drops as
# NETFILTER_DROP.
#
#   pfc (client) c0 ── r0 [pfr router] r1 ── s0 (server) pfs
set -euo pipefail
cd "$(dirname "$0")/.."
teardown() {
	for ns in pfc pfr pfs; do
		ip netns pids $ns 2>/dev/null | xargs -r kill 2>/dev/null || true
		ip netns del $ns 2>/dev/null || true
	done
}
teardown
OUT=$(mktemp -d)
trap 'teardown; rm -rf "$OUT"' EXIT

for ns in pfc pfr pfs; do ip netns add $ns; ip -n $ns link set lo up; done
ip link add c0 netns pfc type veth peer name r0 netns pfr
ip link add s0 netns pfs type veth peer name r1 netns pfr
ip -n pfc addr add 10.10.1.1/24 dev c0
ip -n pfr addr add 10.10.1.254/24 dev r0
ip -n pfr addr add 10.10.2.254/24 dev r1
ip -n pfs addr add 10.10.2.1/24 dev s0
for l in "pfc c0" "pfr r0" "pfr r1" "pfs s0"; do set -- $l; ip -n $1 link set $2 up; done
ip -n pfc route add default via 10.10.1.254
ip -n pfs route add default via 10.10.2.254
ip netns exec pfr sysctl -qw net.ipv4.ip_forward=1
ip netns exec pfr nft -f - <<'NFT'
table inet pf {
  chain forward {
    type filter hook forward priority 0;
    meta l4proto tcp numgen random mod 1000 == 0 drop
  }
}
NFT
ip netns exec pfs iperf3 -s -D -1
sleep 0.5

# ip netns exec gives the router a fresh /sys; tracefs must be mounted there.
ip netns exec pfr sh -c 'mount -t tracefs nodev /sys/kernel/tracing && exec "$@"' sh \
	python3 -B -m packetforge run -i r0 -i r1 -o "$OUT/run.json" -- \
	ip netns exec pfc iperf3 -c 10.10.2.1 -t 5 -J

python3 -B -m packetforge report "$OUT/run.json" >/dev/null

python3 - "$OUT/run.json" <<'PY'
import json, sys
run = json.load(open(sys.argv[1]))
s = run["samples"]
reasons = {}
for x in s:
    for k, v in (x["drop_reasons"] or {}).items():
        reasons[k] = reasons.get(k, 0) + v
checks = {
    "at least 4 samples": len(s) >= 4,
    "iperf3 goodput merged into samples": sum(1 for x in s if x.get("transfer")) >= 4,
    "router forwarded the transfer": max(x["ifaces"]["r0"]["rx_bps"] for x in s) > 1e7,
    "retransmits reported": (run["transfer"] or {}).get("retransmits", 0) > 0,
    "firewall drops seen as NETFILTER_DROP": reasons.get("NETFILTER_DROP", 0) > 0,
    "exit code kept": run["exit_code"] == 0,
}
for name, ok in checks.items():
    print(f"{'ok  ' if ok else 'FAIL'} {name}")
sys.exit(0 if all(checks.values()) else 1)
PY
