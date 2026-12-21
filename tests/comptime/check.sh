# Sourced by ./nabla test. Compare the frontend output before C optimization.
(
    dir=tests/comptime
    "${CC:-cc}" -std=c11 -Wall -Werror "$dir/mirror.c" -o "$tmp/mirror"
    "$tmp/mirror" > "$tmp/layout.expected"
    printf '%s\n' 70347 -9223372036854775808 -2 9223372036854775807 1 > "$tmp/arithmetic.expected"

    reject_constant() {
        local code=$1 source=$2 status=0
        NABLA_DIAGNOSTICS=1 "$compiler" <<< "$source" > /dev/null 2> "$tmp/err" || status=$?
        if [[ $status != 1 ]] || ! grep -Eq "\"code\":[[:space:]]*\"$code\"" "$tmp/err"; then
            echo "expected $code from $compiler for $source" >&2
            cat "$tmp/err" >&2
            exit 1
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

    for compiler in "$tmp/first" "$tmp/second"; do
        for fixture in layout arithmetic; do
            translate "$compiler" "$dir/$fixture.nbl"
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
        reject_constant E100 'fn main() -> i64 := comptime(at(0));'
        reject_constant E100 'fn main() -> i64 := comptime(0 && at(0));'
        reject_constant E100 'fn main() -> i64 { let n = 42; return comptime(n); }'
        reject_constant E101 'enum E { A } fn main() -> i64 := offset_of(E, A);'
        reject_constant E101 'fn main() -> i64 := comptime(offset_of(i64, x));'
    done
)
echo 'Both compiler generations passed constant folding and layout checks'
