#!/usr/bin/env bash
# Reproduce the frozen source and compare the two independent build paths.
set -euo pipefail
export LC_ALL=C
unset NABLA_LIBRARY NABLA_DIAGNOSTICS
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
git archive "$modern" nabla bootstrap compiler tools std | tar -x -C "$work/modern"
python3 "$work/modern/tools/modules.py" "$work/modern/compiler/main.nbl" |
    sed 's/[[:space:]]*$//' > "$work/modern.nbl"
cmp bootstrap/modern.nbl "$work/modern.nbl"
# The --previous digest covers expanded input with module boundaries.
# Compare its translation of the normalized snapshot with the reader's.
"$work/modern/nabla" emit-c "$work/modern.nbl" > "$work/historical.c"
python3 bootstrap/seed.py > "$work/reader.c"
"${CC:-cc}" -std=gnu11 -O0 -fwrapv -include bootstrap/runtime.h \
    "$work/reader.c" -o "$work/reader"
"$work/reader" < "$work/modern.nbl" > "$work/reader-modern.c"
cmp "$work/historical.c" "$work/reader-modern.c"

./nabla emit-c compiler/main.nbl > "$work/snapshot.c"
./nabla --previous emit-c compiler/main.nbl > "$work/previous.c"
test -s "$work/snapshot.c"
cmp "$work/snapshot.c" "$work/previous.c"
./nabla bootstrap --export "$work/kit" >&2
cmp "$work/snapshot.c" "$work/kit/compiler.c"
sha256sum "$work/snapshot.c" | cut -d' ' -f1
