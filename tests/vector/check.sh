(
    mkdir -p "$tmp/vector/std"
    cp std/vector.nbl "$tmp/vector/std/"
    cp tests/vector/trace.nbl "$tmp/vector/"
    python3 tools/modules.py "$tmp/vector/trace.nbl" > "$tmp/vector/input.nbl"
    for compiler in "$tmp/first" "$tmp/second"; do
        translate "$compiler" "$tmp/vector/input.nbl"
        "$tmp/program" </dev/null > "$tmp/vector/output"
        cmp /dev/null "$tmp/vector/output"
    done
)
echo 'Both compiler generations passed i64 vector checks'
