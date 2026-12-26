(
    mkdir -p "$tmp/bsearch/std"
    cp std/arena.nbl std/words.nbl std/bsearch.nbl "$tmp/bsearch/std/"
    cp tests/bsearch/trace.nbl "$tmp/bsearch/"
    cp examples/bsearch.nbl "$tmp/bsearch/example.nbl"
    python3 tools/modules.py "$tmp/bsearch/trace.nbl" > "$tmp/bsearch/trace.input.nbl"
    python3 tools/modules.py "$tmp/bsearch/example.nbl" > "$tmp/bsearch/example.input.nbl"
    printf '0\n0\n1\n3\n3\n5\n' > "$tmp/bsearch/example.expected"
    for compiler in "$tmp/first" "$tmp/second"; do
        python3 tools/modules.py --check "$compiler" std/bsearch.nbl > "$tmp/bsearch/lib.c"
        compile_c "$tmp/bsearch/lib.c" "$tmp/bsearch/lib.o" -c
        translate "$compiler" "$tmp/bsearch/trace.input.nbl"
        "$tmp/program" </dev/null > "$tmp/bsearch/trace.output"
        cmp /dev/null "$tmp/bsearch/trace.output"
        translate "$compiler" "$tmp/bsearch/example.input.nbl"
        "$tmp/program" </dev/null > "$tmp/bsearch/example.output"
        diff -u "$tmp/bsearch/example.expected" "$tmp/bsearch/example.output"
    done
)
echo 'Both compiler generations passed binary search checks'
