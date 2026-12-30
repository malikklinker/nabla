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
if [[ ${2:-} == frozen || ${2:-} == diamond || ${2:-} == source || ${2:-} == chain || ${2:-} == loop || ${2:-} == statements ]]; then
    if [[ $2 == statements ]]; then
        programs=(probe native)
    elif [[ $2 == chain ]]; then
        programs=(chain obligations native)
        mismatch='expected `Validated`, found `CheckedBranch`'
    elif [[ $2 != frozen && $2 != loop ]]; then
        if [[ $2 == source ]]; then
            programs=(source_probe "${@:3}")
        else
            programs=(diamond_probe effects native_effects)
        fi
        mismatch='expected `CheckedDiamond`, found `Diamond`'
    else
        programs=("$2" native "${@:3}")
        mismatch='expected `CheckedSnapshot`, found `Snapshot`'
    fi
    python3 tools/modules.py compiler/main.nbl | "$work/first" > "$work/second.c"
    compile second
    for generation in first second; do
        compiler="$work/$generation"
        if [[ $2 != statements ]]; then
            if python3 tools/modules.py --check "$compiler" "$work/unchecked.nbl" 2>"$work/error"; then
                echo "Accepted unchecked input" >&2
                exit 1
            fi
            grep -Fq "error[E020]: type mismatch: $mismatch" "$work/error" ||
                { cat "$work/error" >&2; exit 1; }
        fi
        for name in "${programs[@]}"; do
            python3 tools/modules.py --compile "$compiler" "$work/$name.nbl" > "$compiler.$name.c"
            compile "$generation.$name"
        done
    done
    exit 0
fi
python3 tools/modules.py compiler/ir_main.nbl | "$work/first" > "$work/ir.c"
compile ir
python3 tools/modules.py compiler/mlir_main.nbl | "$work/first" > "$work/mlir.c"
compile mlir
python3 tools/modules.py --check "$work/ir" "$work/corpus.nbl" > "$work/first.ir"
python3 tools/modules.py --compile "$work/first" "$work/native.nbl" > "$work/native.c"
compile native
"$work/native" </dev/null > "$work/first.out"
