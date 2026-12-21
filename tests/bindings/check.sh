(
    python3 tools/modules.py tests/bindings/client.nbl > "$tmp/bindings.nbl"
    python3 tools/modules.py tests/bindings/operators.nbl > "$tmp/operators.nbl"
    mkdir "$tmp/binding-test"
    cp compiler/{scanner,symbols}.nbl tests/bindings/full.nbl "$tmp/binding-test/"
    python3 tools/modules.py "$tmp/binding-test/full.nbl" > "$tmp/full.nbl"
    for compiler in "$tmp/first" "$tmp/second"; do
        translate "$compiler" "$tmp/full.nbl"
        printf 'Ar Ba Ar Az Ba Az Ar' | "$tmp/program" > "$tmp/actual"
        cmp /dev/null "$tmp/actual"
        translate "$compiler" "$tmp/bindings.nbl"
        "$tmp/program" </dev/null > "$tmp/actual"
        printf ABCDE | diff -u - "$tmp/actual"
        python3 tests/bindings/reject.py "$compiler" "$tmp/operators.nbl"
    done
)
echo 'Both compiler generations passed binding and Binary evidence checks'
