#!/bin/bash
# Build exclusively from tracked HEAD, then test the extracted distribution.
set -euo pipefail
test "$(uname -sm)" = "Linux x86_64"
revision=$(git rev-parse HEAD)
version=$(git show HEAD:VERSION)
[[ $version =~ ^[0-9]+\.[0-9]+\.[0-9]+(-[a-z]+\.[0-9]+)?$ ]]
if [[ "${GITHUB_REF_TYPE:-}" == tag ]]; then test "$GITHUB_REF_NAME" = "v$version"; fi
name=packetforge-$version
out=$(realpath -m "${1:-dist}/$name")
mkdir -p "$out"
build=$(mktemp -d)
trap 'rm -rf "$build"' EXIT
git archive --prefix="$name/" HEAD | tar -x -C "$build"
cd "$build/$name"
echo "$revision" > COMMIT
tar -C "$build" -czf "$out/$name-source.tar.gz" "$name"
make all test
bash scripts/test-install.sh
# The runtime archive ships precompiled objects, CLI, installer and license.
runtime="$name-linux-amd64"
mkdir -p "../$runtime/cmd/packetforge" "../$runtime/scripts"
cp VERSION COMMIT LICENSE docs/installation.md "../$runtime/"
cp scripts/install.py "../$runtime/scripts/"
cp cmd/packetforge/{packetforge.py,pf_*.py,*.bpf.o} "../$runtime/cmd/packetforge/"
cat > "../$runtime/install.sh" <<'INSTALL'
#!/bin/sh
set -eu
cd "$(dirname "$0")"
test "$(uname -sm)" = "Linux x86_64"
case "${1:-install}" in
install|uninstall) python3 -I scripts/install.py "${1:-install}" "${PREFIX:-/usr/local}" "$(cat COMMIT)" ;;
*) exit 2 ;;
esac
INSTALL
tar -C "$build" -czf "$out/$runtime.tar.gz" "$runtime"
mkdir ../extract
tar -xzf "$out/$runtime.tar.gz" -C ../extract
export PREFIX="$build/sandbox"
sh "../extract/$runtime/install.sh"
"$PREFIX/bin/packetforge" version | grep -F "$revision"
"$PREFIX/bin/packetforge" doctor --profile monitor --json
"$PREFIX/bin/packetforge" inspect --output ../host.json
"$PREFIX/bin/packetforge" monitor --stats-only --once --interval .1 -i lo
sh "../extract/$runtime/install.sh" uninstall
test ! -e "$PREFIX/bin/packetforge"
python3 - "$out/$name-sbom.json" <<'PY'
import json,sys
from pathlib import Path
packages=json.loads(Path("dashboard/package-lock.json").read_text())["packages"]
modules=[line.split()[:2] for line in Path("cmd/packetforge/firewall/go.sum").read_text().splitlines() if "/go.mod " not in line]
print(json.dumps(dict(version=Path("VERSION").read_text().strip(),commit=Path("COMMIT").read_text().strip(),
    scope="CLI runtime requirements and source dependency inventory",
    runtime=["Linux amd64","Python >=3.10","libbpf.so.1","optional ethtool and pciutils"],
    npm={k:v.get("version") for k,v in packages.items() if k},go_checksums_modules=modules),indent=2),
    file=open(sys.argv[1],"w"))
PY
cat CHANGELOG.md docs/limitations.md > "$out/$name-notes.md"
cd "$out"
sha256sum "$name"-{source.tar.gz,linux-amd64.tar.gz,sbom.json,notes.md} > "$name-checksums.sha256"
sha256sum -c "$name-checksums.sha256"
