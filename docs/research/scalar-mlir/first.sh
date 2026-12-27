#!/usr/bin/env bash
# The CLI exposes only the second generation. Repeat its pinned build up to
# the first in the harness's private directory, without changing the driver.
set -euo pipefail
export LC_ALL=C
unset NABLA_LIBRARY NABLA_DIAGNOSTICS
work=$1
compile() {
    "${CC:-cc}" -std=gnu11 -O1 -Wall -Werror -Wshadow -Wno-overflow -fwrapv \
        -include bootstrap/runtime.h "$work/$1.c" -o "$work/$1" "${@:2}"
}
python3 bootstrap/seed.py > "$work/reader.c"
compile reader -O0
"$work/reader" < bootstrap/modern.nbl > "$work/modern.c"
digest=38b87f6233b2ca0f76e5d9bd9fa1506613853e23b7b0e42d62e1270dbae90c34
(cd "$work" && echo "$digest  modern.c" | sha256sum --check --status -)
compile modern
python3 tools/modules.py compiler/main.nbl | "$work/modern" > "$work/first.c"
compile first
python3 tools/modules.py compiler/ir_main.nbl | "$work/first" > "$work/ir.c"
compile ir
python3 tools/modules.py --check "$work/ir" "$work/corpus.nbl" > "$work/first.ir"
python3 tools/modules.py --compile "$work/first" "$work/native.nbl" > "$work/native.c"
compile native
"$work/native" </dev/null > "$work/first.out"
