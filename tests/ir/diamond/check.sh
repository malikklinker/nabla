# Sourced from tests/ir/check.sh. This graph is only a verifier fixture.
(
    dir=tests/ir/diamond
    python3 tools/modules.py "$dir/dominance.nbl" > "$tmp/dominance.nbl"
    for compiler in "$tmp/first" "$tmp/second"; do
        translate "$compiler" "$tmp/dominance.nbl"
        "$tmp/program" </dev/null
        if python3 tools/modules.py --check "$compiler" "$dir/forge.nbl" >/dev/null 2>"$tmp/diamond.err"; then
            echo "Unexpected acceptance of forged diamond" >&2
            exit 1
        fi
        grep -Fq E113 "$tmp/diamond.err" || { cat "$tmp/diamond.err" >&2; exit 1; }
    done
)
echo 'Both compiler generations passed diamond dominance checks'
