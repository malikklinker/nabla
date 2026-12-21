# Sourced by ./nabla test. Compare the frontend output before C optimization.
(
    dir=tests/comptime
    "${CC:-cc}" -std=c11 -Wall -Werror "$dir/mirror.c" -o "$tmp/mirror"
    "$tmp/mirror" > "$tmp/layout.expected"
    printf '%s\n' 0 80 72 128 9223372036854775800 > "$tmp/array.expected"
    printf '%s\n' 24 48 96 40 16 > "$tmp/specialized.expected"
    printf '%s\n' 12 192 -9223372036854775808 96 96 > "$tmp/named.expected"
    python3 tools/modules.py "$dir/named.nbl" > "$tmp/named.nbl"
    python3 "$dir/array_limits.py" "$tmp"
    printf '%s\n' 70347 -9223372036854775808 -2 9223372036854775807 1 > "$tmp/arithmetic.expected"

    reject_constant() {
        local code=$1 source=$2 status=0
        NABLA_DIAGNOSTICS=1 "$compiler" <<< "$source" > /dev/null 2> "$tmp/err" || status=$?
        if [[ $status != 1 ]] || ! grep -Eq "\"code\":[[:space:]]*\"$code\"" "$tmp/err"; then
            echo "expected $code from $compiler for $source" >&2
            cat "$tmp/err" >&2
            exit 1
        fi
        if [[ $# -ge 3 ]]; then
            python3 - "$tmp/err" "$source" "$3" "${4:-}" <<'PYTHON'
import json
import sys

path, source, token, related = sys.argv[1:]
with open(path) as stream:
    diag = json.load(stream)
for key, name in (("", token), ("related", related)):
    if name:
        span = diag[key] if key else diag
        start = source.rindex(name)
        assert (span["start"], span["end"]) == (start, start + len(name)), diag
PYTHON
        fi
    }

    # The same arithmetic oracle as the runtime suite, folded by Nabla.
    python3 tests/numeric/generate.py "$tmp/fold.expected" |
        sed -E 's/; bits\((.*)\);$/; bits(comptime(\1));/' > "$tmp/fold.nbl"
    grep -q 'bits(comptime(' "$tmp/fold.nbl"
    overflow='type A0 { x: i64 }'
    for ((i = 1; i <= 60; ++i)); do
        overflow+=" type A$i { x: A$((i-1)), y: A$((i-1)) }"
    done

    # Re-expanding earlier initializers here would require 2^60 leaves.
    {
        echo 'const C0 = 1;'
        for ((i = 1; i <= 60; ++i)); do
            echo "const C$i = C$((i-1)) + C$((i-1));"
        done
        echo 'fn main() -> i64 := C60 != 1152921504606846976;'
    } > "$tmp/chain.nbl"

    for compiler in "$tmp/first" "$tmp/second"; do
        for fixture in layout arithmetic array specialized named; do
            input="$dir/$fixture.nbl"
            if [[ $fixture == named ]]; then input="$tmp/named.nbl"; fi
            translate "$compiler" "$input"
            "$tmp/program" < /dev/null > "$tmp/actual"
            diff -u "$tmp/$fixture.expected" "$tmp/actual"
            if [[ $compiler == "$tmp/first" ]]; then
                cp "$tmp/program.c" "$tmp/$fixture.first.c"
            else
                cmp "$tmp/program.c" "$tmp/$fixture.first.c"
            fi
            if [[ $fixture == arithmetic ]]; then
                if ! grep -q '70347LL' "$tmp/program.c" || grep -q '1234LL' "$tmp/program.c"; then
                    echo "expected the frontend to fold 1234 * 57 + 9" >&2
                    exit 1
                fi
                if grep -q '9223372036854775808LL' "$tmp/program.c"; then
                    echo "minimum i64 emitted with out-of-range signed magnitude" >&2
                    exit 1
                fi
            elif grep -Eq 'sizeof|_Alignof|offsetof' "$tmp/program.c"; then
                echo "layout queries should be resolved before C compilation" >&2
                exit 1
            fi
        done
        translate "$compiler" <(sed 's/array_size(/size_of(/g' "$dir/specialized.nbl")
        "$tmp/program" </dev/null > "$tmp/actual"
        diff -u "$tmp/specialized.expected" "$tmp/actual"
        translate "$compiler" "$tmp/chain.nbl"
        "$tmp/program" </dev/null
        translate "$compiler" "$tmp/fold.nbl"
        "$tmp/program" </dev/null > "$tmp/fold.actual"
        diff -u "$tmp/fold.expected" "$tmp/fold.actual"
        reject_constant E102 "$overflow fn main() -> i64 := 0;"
        reject_constant E102 'fn main() -> i64 := size_of(i64, 0 - 1);'
        reject_constant E102 'fn main() -> i64 := size_of(i64, 1152921504606846976);'
        reject_constant E102 'fn main() -> i64 := size_of(i64, 2305843009213693952);'
        reject_constant E102 'type P { x: i64, y: i64 } fn main() -> i64 := size_of(P, 576460752303423488);'
        reject_constant E100 'fn main() -> i64 := size_of(i64, 0 && at(0));'
        reject_constant E100 'fn main() -> i64 { let n = 2; return size_of(i64, n); }'
        reject_constant E100 'const N = 0 && at(0); fn main() -> i64 := 0;' 'at(0)'
        reject_constant E010 'const N = Later; const Later = 1; fn main() -> i64 := N;'
        reject_constant E012 'const Count = Count + 1; fn main() -> i64 := 0;' Count
        reject_constant E011 'const at = 1; fn main() -> i64 := 0;' at
        reject_constant E011 'const N = 1; fn main() -> i64 { let N = 2; return 0; }' N
        reject_constant E013 'const N = 1; fn main() -> i64 { N = 2; return 0; }' N
        reject_constant E022 'const N = 1; fn main() -> i64 := N();' N
        reject_constant E020 'type Box { x: i64 } const N = Box(1); fn main() -> i64 := 0;' 'Box(1)'
        reject_constant E044 'enum Error { Bad } fn value() -> Error!i64 := 1;
            const N = try value(); fn main() -> i64 := N;' try
        reject_constant E010 'fn size<T>() -> i64 := array_size(T, Later);
            const Later = 1; fn main() -> i64 := size<i64>();'
        reject_constant E103 'const N = 0 - 1; fn main() -> i64 := array_size(i64, N);' N
        reject_constant E103 "$(<"$dir/array-negative.nbl")"
        reject_constant E103 'fn main() -> i64 := array_size(i64, 9223372036854775807 + 1);' '9223372036854775807 + 1'
        reject_constant E100 "$(<"$dir/array-runtime.nbl")" 'at(0)'
        reject_constant E102 "$(<"$dir/array-overflow.nbl")"
        reject_constant E102 "$(<"$dir/array-wrap.nbl")"
        reject_constant E020 'type Box { x: i64 } fn main() -> i64 := array_size(i64, Box(1));'
        reject_constant E102 'fn bytes<T>() -> i64 := array_size(T, 576460752303423488);
            type Pair { x: i64, y: i64 } fn main() -> i64 := bytes<i64>() + bytes<Pair>();' 576460752303423488 bytes
        reject_constant E023 'fn bytes<T>() -> i64 := size_of(Later);
            type Later { x: i64 } fn main() -> i64 := bytes<Later>();'
        reject_constant E101 'fn offset<T>() -> i64 := offset_of(T, x); fn main() -> i64 := offset<i64>();'
        reject_constant E101 'fn main() -> i64 := offset_of(i64   , x);' i64
        translate "$compiler" "$tmp/limits.nbl"
        "$tmp/program" </dev/null > "$tmp/limits.actual"
        diff -u "$tmp/limits.expected" "$tmp/limits.actual"
        for source in "$tmp"/oversize-*.nbl; do
            reject_constant E102 "$(<"$source")"
        done
        reject_constant E100 'fn main() -> i64 := comptime(at(0));'
        reject_constant E100 'fn main() -> i64 := comptime(0 && at(0));'
        reject_constant E100 'fn main() -> i64 { let n = 42; return comptime(n); }'
        reject_constant E101 'enum E { A } fn main() -> i64 := offset_of(E, A);'
        reject_constant E101 'fn main() -> i64 := comptime(offset_of(i64, x));'
    done
)
echo 'Both compiler generations passed constant folding and layout checks'
