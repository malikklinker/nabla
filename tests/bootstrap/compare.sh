#!/usr/bin/env bash
# Reproduce the frozen source and compare the two independent build paths.
set -euo pipefail
export LC_ALL=C
cd "$(dirname "$0")/../.."
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
revision=3a57e06e4de44c6a064645fbe8495dfc5d7f517e
git archive "$revision" compiler tools | tar -x -C "$work"
# Strip padding from module headers and form-feed file separators.
python3 "$work/tools/modules.py" "$work/compiler/main.nbl" |
    sed 's/[[:space:]]*$//' > "$work/snapshot.nbl"
cmp bootstrap/previous.nbl "$work/snapshot.nbl"
modern=b0eb1c003294d930dcc2b0927ef9086639c6bbcf
mkdir "$work/modern"
git archive "$modern" compiler tools std | tar -x -C "$work/modern"
python3 "$work/modern/tools/modules.py" "$work/modern/compiler/main.nbl" |
    sed 's/[[:space:]]*$//' > "$work/modern.nbl"
cmp bootstrap/modern.nbl "$work/modern.nbl"
./nabla emit-c compiler/main.nbl > "$work/snapshot.c"
./nabla --previous emit-c compiler/main.nbl > "$work/previous.c"
test -s "$work/snapshot.c"
cmp "$work/snapshot.c" "$work/previous.c"
sha256sum "$work/snapshot.c" | cut -d' ' -f1
