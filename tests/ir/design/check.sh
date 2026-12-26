# Sourced by the driver. Keep the design experiment separate from emit-ir.
(
    dir=tests/ir/design
    python3 tools/modules.py "$dir/demo.nbl" > "$tmp/design.nbl"
    python3 tools/modules.py "$dir/counterexamples.nbl" > "$tmp/counterexamples.nbl"
    for compiler in "$tmp/first" "$tmp/second"; do
        translate "$compiler" "$dir/native.nbl"
        "$tmp/program" </dev/null > "$tmp/native.trace"
        printf '0A0B01' | diff -u - "$tmp/native.trace"
        translate "$compiler" "$tmp/design.nbl"
        "$tmp/program" </dev/null > "$tmp/design.trace"
        diff -u "$tmp/native.trace" "$tmp/design.trace"
        translate "$compiler" "$dir/ordered.nbl"
        "$tmp/program" </dev/null > "$tmp/ordered.trace"
        printf 'B0AB01\n' | diff -u - "$tmp/ordered.trace"
        translate "$compiler" "$tmp/counterexamples.nbl"
        "$tmp/program" </dev/null > "$tmp/counterexamples.trace"
        { printf 'A0B0\n'; cat "$tmp/ordered.trace"; } | diff -u - "$tmp/counterexamples.trace"

        for bad in unchecked raw unvalidated forge bad-arm bad-result unhandled; do
            case "$bad" in
                unchecked) reason='expected `CheckedSource`, found `Source`' ;;
                raw) reason='expected `CheckedBranch`, found `Branch`' ;;
                unvalidated) reason='expected `Validated`, found `CheckedBranch`' ;;
                unhandled) reason='error[E040]: unhandled result' ;;
                forge) reason='E113' ;;
                bad-arm) reason='error[E020]: type mismatch: expected `Arm`, found `i64`' ;;
                bad-result) reason='error[E020]: type mismatch: expected `i64`, found `Arm`' ;;
            esac
            if python3 tools/modules.py --check "$compiler" "$dir/$bad.nbl" > /dev/null 2> "$tmp/design.err"; then
                echo "Unexpected acceptance of $bad" >&2
                exit 1
            fi
            grep -Fq "$reason" "$tmp/design.err" || { cat "$tmp/design.err" >&2; exit 1; }
        done
    done
)
echo 'Both compiler generations passed the checked IR design experiment'
