(
    mkdir -p "$tmp/names/std"
    cp std/names.nbl "$tmp/names/std/"
    cp tests/names/trace.nbl "$tmp/names/"
    python3 tools/modules.py "$tmp/names/trace.nbl" > "$tmp/names/input.nbl"
    # Ar and Ba have equal hashes. The next line supplies one more distinct
    # identifier than will fit in a fresh pool, then repeats the first.
    python3 - >> "$tmp/names/input.nbl" <<'PY'
print("\n//Ar Ba Ar Ba Arr")
print("//" + "".join("n%05d " % i for i in range(40961)) + "n00000")
PY
    for compiler in "$tmp/first" "$tmp/second"; do
        translate "$compiler" "$tmp/names/input.nbl"
        "$tmp/program" < "$tmp/names/input.nbl" > "$tmp/names/output"
        cmp /dev/null "$tmp/names/output"
    done
)
echo 'Both compiler generations passed source name checks'
