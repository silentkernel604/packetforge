#!/bin/bash
# Capture arguments in-process. No credentials, network request or real tag.
set -euo pipefail
function gh() {
  test "$1 $2" = "release create"
  test "$3" = "v$(cat VERSION)"
  [[ " $* " == *" --draft "* && " $* " == *" --verify-tag "* ]]
  for f in "${@: -5}"; do test -s "$f"; done
  echo "Draft arguments verified"
}
export -f gh
GITHUB_REF_NAME="v$(cat VERSION)" bash scripts/draft.sh
if GITHUB_REF_NAME=v0.0.0 bash scripts/draft.sh; then exit 1; fi
