(
    mkdir -p "$tmp/map/std"
    cp std/map.nbl "$tmp/map/std/"
    cp tests/map/trace.nbl "$tmp/map/"
    python3 tools/modules.py "$tmp/map/trace.nbl" > "$tmp/map/input.nbl"
    for compiler in "$tmp/first" "$tmp/second"; do
        translate "$compiler" "$tmp/map/input.nbl"
        "$tmp/program" </dev/null > "$tmp/map/output"
        cmp /dev/null "$tmp/map/output"
    done
)
echo 'Both compiler generations passed i64 map checks'
