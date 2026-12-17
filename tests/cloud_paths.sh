#!/usr/bin/env bash
# Disposable namespace simulation only. Never retain as cloud performance evidence.
set -euo pipefail
test "$(readlink /proc/self/ns/net)" != "$(readlink /proc/1/ns/net)"
mount -t sysfs sysfs /sys
test "$(ls /sys/class/net)" = lo
tmp=$(mktemp -d)
client="pf-c-$$"
server="pf-s-$$"
cleanup() {
  if [[ -n ${pid:-} ]]; then kill "$pid" || true; fi
  ip netns del "$client" || true
  ip netns del "$server" || true
  rm -rf "$tmp"
}
trap cleanup EXIT
ip netns add "$client"
ip netns add "$server"
for ns in "$client" "$server"; do ip -n "$ns" link set lo up; done
ip link add left type veth peer name c0 netns "$client"
ip link add right type veth peer name s0 netns "$server"
ip -n "$client" link add direct type veth peer name peer netns "$server"
for d in left right; do ip link set "$d" up; done
ip addr add 10.81.0.20/24 dev left
ip addr add 10.82.0.20/24 dev right
ip -n "$client" addr add 10.81.0.10/24 dev c0
ip -n "$server" addr add 10.82.0.30/24 dev s0
ip -n "$client" addr add 10.83.0.10/24 dev direct
ip -n "$server" addr add 10.83.0.30/24 dev peer
for dev in c0 direct; do ip -n "$client" link set "$dev" up; done
for dev in s0 peer; do ip -n "$server" link set "$dev" up; done
ip -n "$client" route add 10.82.0.30/32 via 10.81.0.20
ip -n "$server" route add 10.81.0.10/32 via 10.82.0.20
echo 1 > /proc/sys/net/ipv4/ip_forward
export PF_CLIENT="$client"
# Stand in for management SSH inside the test only.
cat > "$tmp/ssh" <<'SH'
#!/bin/sh
set -eu
test "$4" = 10.80.0.10
shift 4
test "$1" = iperf3
exec ip netns exec "$PF_CLIENT" "$@"
SH
chmod +x "$tmp/ssh"
export PATH="$tmp:$PATH"
ip netns exec "$server" iperf3 -s > "$tmp/server.log" &
pid=$!
sleep 1
cat > "$tmp/direct.json" <<'JSON'
{"isolated":true,"path":"direct","source":"10.83.0.10","server":"10.83.0.30","interfaces":["direct"],"budget_mbps":4}
JSON
cat > "$tmp/routed.json" <<'JSON'
{"isolated":true,"path":"routed","source":"10.81.0.10","server":"10.82.0.30","client":"10.80.0.10","interfaces":["left","right"],"budget_mbps":4}
JSON
run=(python3 -B benchmarks/runner.py run linux --no-bpf --monitoring standard --seconds 2 --repeat 1 --stream-mbps 1)
ip netns exec "$client" "${run[@]}" --cloud "$tmp/direct.json" --interfaces direct --iperf 10.83.0.30 --profiles tcp-single --output "$tmp/base"
for profile in tcp-single tcp-multiple tcp-bidirectional udp-single; do
  "${run[@]}" --cloud "$tmp/routed.json" --interfaces left right --client 10.80.0.10 --iperf 10.82.0.30 --profiles "$profile" --output "$tmp/$profile"
done
echo 'PASS disposable direct and routed path simulation'
