# Sourced from tests/ir/check.sh. Keep this fixed graph separate from emit-ir.
(
    dir=tests/ir/diamond
    python3 tools/modules.py "$dir/dominance.nbl" > "$tmp/dominance.nbl"
    python3 tools/modules.py "$dir/paths.nbl" > "$tmp/paths.nbl"
    python3 tools/modules.py "$dir/effects.nbl" > "$tmp/diamond-effects.nbl"
    for compiler in "$tmp/first" "$tmp/second"; do
        translate "$compiler" "$tmp/dominance.nbl"
        "$tmp/program" </dev/null
        translate "$compiler" "$tmp/paths.nbl"
        "$tmp/program" </dev/null > "$tmp/diamond-pure.trace"
        diff -u /dev/null "$tmp/diamond-pure.trace"
        translate "$compiler" "$dir/native_effects.nbl"
        "$tmp/program" </dev/null > "$tmp/diamond-native.trace"
        printf 'ERJ256\nELJ-7\nELJ4294967296\nERJ0\nELJ-7\n' | diff -u - "$tmp/diamond-native.trace"
        translate "$compiler" "$tmp/diamond-effects.nbl"
        "$tmp/program" </dev/null > "$tmp/diamond.trace"
        # The final two rows invert the branch but preserve the last two returns.
        { cat "$tmp/diamond-native.trace"; printf 'ELJ0\nERJ-7\n'; } | diff -u - "$tmp/diamond.trace"
        if python3 tools/modules.py --check "$compiler" "$dir/forge.nbl" >/dev/null 2>"$tmp/diamond.err"; then
            echo "Unexpected acceptance of forged diamond" >&2
            exit 1
        fi
        grep -Fq E113 "$tmp/diamond.err" || { cat "$tmp/diamond.err" >&2; exit 1; }
        if python3 tools/modules.py --check "$compiler" "$dir/unchecked.nbl" >/dev/null 2>"$tmp/diamond.err"; then
            echo "Unexpected acceptance of unchecked diamond" >&2
            exit 1
        fi
        grep -Fq 'error[E020]: type mismatch: expected `CheckedDiamond`, found `Diamond`' "$tmp/diamond.err" ||
            { cat "$tmp/diamond.err" >&2; exit 1; }
    done
)
echo 'Both compiler generations passed diamond dominance, execution and trace checks'
