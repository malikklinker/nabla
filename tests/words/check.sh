(
    mkdir -p "$tmp/words/std"
    cp std/arena.nbl std/words.nbl "$tmp/words/std/"
    cp tests/words/trace.nbl "$tmp/words/"
    python3 tools/modules.py "$tmp/words/trace.nbl" > "$tmp/words/input.nbl"
    for compiler in "$tmp/first" "$tmp/second"; do
        translate "$compiler" "$tmp/words/input.nbl"
        "$tmp/program" </dev/null > "$tmp/words/output"
        cmp /dev/null "$tmp/words/output"
    done
)
echo 'Both compiler generations passed words view checks'
