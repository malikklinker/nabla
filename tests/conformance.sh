# Sourced by ./nabla test. Run both generations against fixed expectations.
for compiler in "$tmp/first" "$tmp/second"; do
    for src in tests/compile-pass/*.nbl; do
        name=$(basename "$src" .nbl)
        input=tests/runtime/$name.in
        output=tests/runtime/$name.out
        [[ -f $input ]] || input=/dev/null
        [[ -f $output ]] || output=/dev/null
        translate "$compiler" "$src"
        "$tmp/program" < "$input" > "$tmp/actual"
        diff -u "$output" "$tmp/actual"
    done
    : > "$tmp/diagnostics"
    for src in tests/compile-fail/*.nbl; do
        if translate "$compiler" "$src" 2>"$tmp/err"; then
            echo "unexpected acceptance: $src" >&2
            exit 1
        fi
        if grep -q '^E001 byte' "$tmp/err"; then
            printf '%s ' "$(basename "$src" .nbl)" >> "$tmp/diagnostics"
            cat "$tmp/err" >> "$tmp/diagnostics"
        else
            grep -q 'error:' "$tmp/err" || { cat "$tmp/err"; exit 1; }
        fi
    done
    diff -u tests/diagnostics/expected "$tmp/diagnostics"
done
echo 'Both compiler generations passed conformance'
