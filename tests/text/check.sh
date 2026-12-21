(
    mkdir -p "$tmp/text/std"
    cp std/arena.nbl std/text.nbl "$tmp/text/std/"
    cp tests/text/trace.nbl "$tmp/text/"
    python3 tools/modules.py "$tmp/text/trace.nbl" > "$tmp/text/input.nbl"
    for compiler in "$tmp/first" "$tmp/second"; do
        translate "$compiler" "$tmp/text/input.nbl"
        "$tmp/program" </dev/null > "$tmp/text/output"
        cmp /dev/null "$tmp/text/output"
    done
)
echo 'Both compiler generations passed text view checks'
