#!/usr/bin/env bash
# Compare both routes while compiler source is still seed-compatible.
set -euo pipefail
cd "$(dirname "$0")/../.."
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
./nabla emit-c compiler/main.nbl > "$work/direct.c"
./nabla --previous emit-c compiler/main.nbl > "$work/previous.c"
test -s "$work/direct.c"
cmp "$work/direct.c" "$work/previous.c"
sha256sum "$work/direct.c" | cut -d' ' -f1
