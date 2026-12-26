# Sourced by the driver. Keep the design experiment separate from emit-ir.
(
    dir=tests/ir/design
    python3 tools/modules.py "$dir/demo.nbl" > "$tmp/design.nbl"
    for compiler in "$tmp/first" "$tmp/second"; do
        translate "$compiler" "$dir/native.nbl"
        "$tmp/program" </dev/null > "$tmp/native.trace"
        printf '0A0B01' | diff -u - "$tmp/native.trace"
        translate "$compiler" "$tmp/design.nbl"
        "$tmp/program" </dev/null > "$tmp/design.trace"
        diff -u "$tmp/native.trace" "$tmp/design.trace"
        for bad in unchecked raw unvalidated forge; do
            case "$bad" in
                unchecked) reason='expected `CheckedSource`, found `Source`' ;;
                raw) reason='expected `CheckedBranch`, found `Branch`' ;;
                unvalidated) reason='expected `Validated`, found `CheckedBranch`' ;;
                forge) reason='E113' ;;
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
