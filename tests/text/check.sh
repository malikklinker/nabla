(
    mkdir -p "$tmp/text/std"
    cp std/arena.nbl std/text.nbl "$tmp/text/std/"
    cp tests/text/trace.nbl "$tmp/text/"
    python3 tools/modules.py "$tmp/text/trace.nbl" > "$tmp/text/input.nbl"
    python3 tools/modules.py tests/text/find.nbl > "$tmp/text/find.nbl"
    for compiler in "$tmp/first" "$tmp/second"; do
        translate "$compiler" "$tmp/text/input.nbl"
        "$tmp/program" </dev/null > "$tmp/text/output"
        cmp /dev/null "$tmp/text/output"
        translate "$compiler" "$tmp/text/find.nbl"
        python3 tests/text/find.py "$tmp/program"
    done
)
echo 'Both compiler generations passed text view checks'
