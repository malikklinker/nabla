# Work in a private directory so the fixture imports the actual library.
(
    mkdir "$tmp/arena"
    cp std/arena.nbl tests/arena/trace.nbl tests/arena/invalid.nbl "$tmp/arena/"
    (cd "$tmp/arena" && python3 "$root/tests/arena/model.py" > model.nbl)
    for case_name in trace invalid model; do
        python3 tools/modules.py "$tmp/arena/$case_name.nbl" > "$tmp/input.nbl"
        for compiler in "$tmp/first" "$tmp/second"; do
            translate "$compiler" "$tmp/input.nbl"
            "$tmp/program" </dev/null > "$tmp/actual"
            if [[ $case_name != model ]]; then
                cmp /dev/null "$tmp/actual"
            else
                cmp "$tmp/arena/expected" "$tmp/actual"
            fi
        done
    done
    source tests/arena/borrow.sh
    source tests/arena/region.sh
)
echo 'Both compiler generations passed arena and overlapping slice checks'
