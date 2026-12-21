# Sourced by ./nabla test. Only expand imports, never rewrite generic calls.
(
    python3 tools/modules.py tests/native/client.nbl > "$tmp/client.nbl"
    check_native() {
        translate "$compiler" "$1"
        "$tmp/program" < /dev/null > "$tmp/actual"
        printf '%s' "$2" | diff -u - "$tmp/actual" || {
            echo "unexpected output from $compiler for $1" >&2
            exit 1
        }
        if [[ $compiler == "$tmp/first" ]]; then
            cp "$tmp/program.c" "$tmp/${1##*/}.first.c"
        else
            cmp "$tmp/program.c" "$tmp/${1##*/}.first.c"
        fi
    }
    for compiler in "$tmp/first" "$tmp/second"; do
        check_native "$tmp/client.nbl" ABCD
        check_native tests/native/effects.nbl 'ABC}BEF'
        check_native tests/native/fallible.nbl 'baAba!'
        check_native tests/generics/evidence.nbl ''
        check_native tests/native/forward.nbl '9H9'
        check_native tests/native/order.nbl '56'
        check_native tests/generics/map.nbl 'AB'
        check_native tests/native/callbacks.nbl 'ABC'
        python3 tests/native/reject.py "$compiler"
    done
)
echo 'Both compiler generations passed native generic checks'
