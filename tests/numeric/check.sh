# Sourced by ./nabla test after building both compilers.
python3 tests/numeric/generate.py "$tmp/numeric.expected" > "$tmp/numeric.nbl"
for compiler in "$tmp/first" "$tmp/second"; do
    translate "$compiler" "$tmp/numeric.nbl"
    "$tmp/program" < /dev/null > "$tmp/numeric.actual"
    diff -u "$tmp/numeric.expected" "$tmp/numeric.actual"
done
echo 'Both compiler generations passed i64 arithmetic checks'
python3 tests/numeric/operators.py "$tmp/operators.expected" > "$tmp/operators.nbl"
for compiler in "$tmp/first" "$tmp/second"; do
    translate "$compiler" "$tmp/operators.nbl"
    "$tmp/program" </dev/null > "$tmp/operators.actual"
    diff -u "$tmp/operators.expected" "$tmp/operators.actual"
done
echo 'Both compiler generations passed folded and runtime operator checks'
(
    mkdir "$tmp/scalar"
    cp compiler/*.nbl tests/numeric/fold_tree.nbl "$tmp/scalar/"
    python3 tools/modules.py "$tmp/scalar/fold_tree.nbl" > "$tmp/scalar-test.nbl"
    for compiler in "$tmp/first" "$tmp/second"; do
        translate "$compiler" "$tmp/scalar-test.nbl"
        "$tmp/program" </dev/null > "$tmp/scalar.out"
        cmp /dev/null "$tmp/scalar.out"
    done
)
