# Sourced by ./nabla test after building both compiler generations.
(
check_trace() {
    local src=tests/errors/$1.nbl
    translate "$compiler" "$src"
    "$tmp/program" < /dev/null > "$tmp/actual"
    printf '%s' "$2" | diff -u - "$tmp/actual" || {
        echo "unexpected trace from $compiler for $src" >&2
        exit 1
    }
}

for compiler in "$tmp/first" "$tmp/second"; do
    check_trace pipeline 'ARra?|ARrBPpba!|ARrBPpCScba*'
    check_trace scopes 'CBEA|DCBA|GFGF'
    check_trace payload '?A?B?C'
    check_trace capture 'ABbxa!|ABbSCDxaE'
    check_trace conditional 'aS|Ra!'
    check_trace standalone "ABCB!"

    for src in tests/errors/fail/*.nbl; do
        case "${src##*/}" in
            binding-escape.nbl) reason='unknown name' ;;
            binding-missing.nbl) reason='expected delimiter' ;;
            binding-unit.nbl) reason='unexpected variant payload' ;;
            defer-result.nbl) reason='defer requires an infallible function call' ;;
            error-type.nbl) reason='error type must be an enum' ;;
            fail-main.nbl) reason='fail requires a fallible function' ;;
            fail-type.nbl|payload-type.nbl) reason='type mismatch' ;;
            missing-err.nbl) reason='non-exhaustive match' ;;
            try-main.nbl) reason='try requires a fallible function' ;;
            try-type.nbl) reason='incompatible error type' ;;
            try-value.nbl) reason='try requires a result' ;;
            unhandled.nbl) reason='unhandled result' ;;
            *) echo "missing expected diagnostic for $src" >&2; exit 1 ;;
        esac
        status=0
        "$compiler" < "$src" > /dev/null 2> "$tmp/err" || status=$?
        if [[ $status != 1 ]] || ! grep -Eq "^E001 byte [0-9]+ .*: $reason$" "$tmp/err"; then
            echo "expected E001 ($reason) from $compiler for $src, got status $status" >&2
            cat "$tmp/err" >&2
            exit 1
        fi
    done
done
)
echo 'Both compiler generations passed typed error and cleanup checks'
