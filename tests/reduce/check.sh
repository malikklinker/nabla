(
    mkdir -p "$tmp/reduce/std"
    cp std/arena.nbl std/words.nbl std/reduce.nbl "$tmp/reduce/std/"
    cp tests/reduce/trace.nbl examples/reduce.nbl "$tmp/reduce/"
    python3 tools/modules.py "$tmp/reduce/trace.nbl" > "$tmp/reduce/input.nbl"
    python3 tools/modules.py "$tmp/reduce/reduce.nbl" > "$tmp/reduce/example.nbl"
    printf 'sum: 42\nmin: -17\nmax: 42\n' > "$tmp/reduce/expected"
    for compiler in "$tmp/first" "$tmp/second"; do
        python3 tools/modules.py --check "$compiler" std/reduce.nbl > "$tmp/reduce/lib.c"
        compile_c "$tmp/reduce/lib.c" "$tmp/reduce/lib.o" -c
        translate "$compiler" "$tmp/reduce/input.nbl"
        "$tmp/program" </dev/null > "$tmp/reduce/output"
        cmp /dev/null "$tmp/reduce/output"
        translate "$compiler" "$tmp/reduce/example.nbl"
        "$tmp/program" </dev/null > "$tmp/reduce/example.out"
        diff -u "$tmp/reduce/expected" "$tmp/reduce/example.out"
    done
)
echo 'Both compiler generations passed word slice reduction checks'
