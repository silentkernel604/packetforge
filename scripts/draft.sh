#!/bin/bash
# Owner-controlled tag workflow only. This command cannot publish a release.
set -euo pipefail
tag="v$(cat VERSION)"
test "$GITHUB_REF_NAME" = "$tag"
name="packetforge-${tag#v}"
dir=dist/$name
(cd "$dir" && sha256sum -c "$name-checksums.sha256")
args=(--draft --verify-tag --title "PacketForge $tag")
if [[ "$tag" == *-* ]]; then args+=(--prerelease); fi
gh release create "$tag" "${args[@]}" --notes-file "$dir/$name-notes.md" "$dir/$name"-{linux-amd64.tar.gz,source.tar.gz,checksums.sha256,sbom.json,notes.md}
