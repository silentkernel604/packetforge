#!/bin/bash
set -euo pipefail
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
cli=$stage/opt/pf/bin/packetforge
make install DESTDIR="$stage" PREFIX=/opt/pf
make install DESTDIR="$stage" PREFIX=/opt/pf
(
 cd "$stage"
 "$cli" version
 "$cli" --version
 "$cli" inspect --output inventory.json
 "$cli" doctor --profile monitor --json | python3 -m json.tool >/dev/null
 "$cli" monitor --stats-only --interface lo --once --interval .1
 "$cli" drops --stats-only --interface lo --once --interval .1
 touch opt/pf/lib/packetforge/local.conf
)
make uninstall DESTDIR="$stage" PREFIX=/opt/pf
test ! -L "$cli"
test -e "$stage/opt/pf/lib/packetforge/local.conf"
test -s "$stage/inventory.json"
