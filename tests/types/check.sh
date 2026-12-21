# Sourced by ./nabla test. Resolve sibling imports before invoking either generation.
(
python3 tools/modules.py tests/types/imports/main.nbl > "$tmp/imported.nbl"
if python3 tools/modules.py tests/types/recursive/a.nbl > /dev/null 2> "$tmp/cycle.err"; then
    echo 'unexpected acceptance of cyclic imports' >&2
    exit 1
fi
grep -F 'E003 byte 10: import cycle through a' "$tmp/cycle.err" > /dev/null || { cat "$tmp/cycle.err" >&2; exit 1; }

printf 'module cut; type Point { x: i64,' > "$tmp/cut.nbl"
printf 'use cut; y: i64 } fn main() -> i64 := Point(0,1).x;' > "$tmp/join.nbl"
for compiler in "$tmp/first" "$tmp/second"; do
    if python3 tools/modules.py --check "$compiler" "$tmp/join.nbl" > /dev/null 2> "$tmp/join.err"; then
        echo "unexpected acceptance of declaration crossing a module boundary" >&2
        exit 1
    fi
    grep -q 'cut.nbl:' "$tmp/join.err" && grep -q 'expected member' "$tmp/join.err" || { cat "$tmp/join.err"; exit 1; }
    translate "$compiler" "$tmp/imported.nbl"
    "$tmp/program" < /dev/null > "$tmp/actual"
    diff -u /dev/null "$tmp/actual"

    translate "$compiler" tests/types/colors.nbl
    "$tmp/program" < /dev/null > "$tmp/actual"
    printf RB | diff -u - "$tmp/actual"
    translate "$compiler" tests/types/nested.nbl
    "$tmp/program" < /dev/null > "$tmp/actual"
    printf AD | diff -u - "$tmp/actual"

    translate "$compiler" tests/types/effects.nbl
    "$tmp/program" < /dev/null > "$tmp/actual"
    printf '?B' | diff -u - "$tmp/actual"

    for src in tests/types/fail/*.nbl; do
        case "${src##*/}" in
            alias-forward.nbl) reason='expected i64' ;;
            alias-scalar.nbl) reason='value is not callable' ;;
            alias-identity.nbl) reason='type mismatch' ;;
            constructor.nbl) reason='wrong argument count' ;;
            duplicate.nbl) reason='duplicate member' ;;
            duplicate-arm.nbl) reason='duplicate match arm' ;;
            field.nbl) reason='unknown member' ;;
            identity.nbl|mixed-arms.nbl|reassign.nbl) reason='type mismatch' ;;
            missing.nbl) reason='non-exhaustive match' ;;
            shadow.nbl) reason='duplicate or shadowed name' ;;
            wrong-enum.nbl) reason='wrong enum in pattern' ;;
            *) echo "missing expected diagnostic for $src" >&2; exit 1 ;;
        esac
        if translate "$compiler" "$src" 2> "$tmp/err"; then
            echo "unexpected acceptance by $compiler of $src" >&2
            exit 1
        fi
        if ! grep -Eq "^E001 byte [0-9]+ .*: $reason$" "$tmp/err"; then
            echo "expected E001 ($reason) from $compiler for $src" >&2
            cat "$tmp/err" >&2
            exit 1
        fi
    done
done
)
echo 'Both compiler generations passed module and nominal type checks'
