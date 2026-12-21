(
    mkdir -p "$tmp/interner/std"
    cp std/arena.nbl std/interner.nbl "$tmp/interner/std/"
    cp tests/interner/trace.nbl "$tmp/interner/"
    python3 tools/modules.py "$tmp/interner/trace.nbl" > "$tmp/interner/input.nbl"
    for compiler in "$tmp/first" "$tmp/second"; do
        translate "$compiler" "$tmp/interner/input.nbl"
        "$tmp/program" </dev/null > "$tmp/interner/output"
        cmp /dev/null "$tmp/interner/output"
    done
)
echo 'Both compiler generations passed interner checks'
