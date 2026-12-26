# Sourced from tests/ir/check.sh before the scalar differential tests.
(
    dir="$tmp/ir-frozen"
    mkdir "$dir"
    cp compiler/*.nbl tests/ir/frozen/*.nbl "$dir/"
    python3 tools/modules.py "$dir/probe.nbl" > "$tmp/probe.nbl"
    python3 tools/modules.py "$dir/reject.nbl" > "$tmp/reject.nbl"
    for compiler in "$tmp/first" "$tmp/second"; do
        translate "$compiler" "$tmp/reject.nbl"
        "$tmp/program" </dev/null
        if python3 tools/modules.py --check "$compiler" "$dir/forge.nbl" >/dev/null 2>"$dir/error"; then
            echo "Unexpected acceptance of forged snapshot" >&2
            exit 1
        fi
        grep -Fq E113 "$dir/error" || { cat "$dir/error" >&2; exit 1; }
        translate "$compiler" "$tmp/probe.nbl"
        mv "$tmp/program" "$compiler.probe"
    done
)
