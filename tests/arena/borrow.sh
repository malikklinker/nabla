# Sourced from check.sh after it stages the hosted arena library.
for case_name in borrow-valid borrow-conditional borrow-mutable borrow-join \
        borrow-distinct borrow-reset-order borrow-names; do
    expected=A
    if [[ $case_name == borrow-valid ]]; then expected=ABA; fi
    cp tests/arena/"$case_name".nbl "$tmp/arena/"
    python3 tools/modules.py "$tmp/arena/$case_name.nbl" > "$tmp/input.nbl"
    for compiler in "$tmp/first" "$tmp/second"; do
        translate "$compiler" "$tmp/input.nbl"
        "$tmp/program" </dev/null > "$tmp/actual"
        printf %s "$expected" | cmp - "$tmp/actual"
        if [[ $compiler == "$tmp/first" ]]; then
            cp "$tmp/program.c" "$tmp/borrow.first.c"
        else
            cmp "$tmp/borrow.first.c" "$tmp/program.c"
        fi
    done
done

for fixture in tests/arena/borrow-fail/*.nbl; do
    cp "$fixture" "$tmp/arena/probe.nbl"
    python3 tools/modules.py "$tmp/arena/probe.nbl" > "$tmp/input.nbl"
    for compiler in "$tmp/first" "$tmp/second"; do
        status=0
        NABLA_DIAGNOSTICS=1 "$compiler" < "$tmp/input.nbl" >/dev/null 2> "$tmp/err" || status=$?
        if [[ $status != 1 ]]; then
            echo "expected E110 from $compiler for $fixture, got status $status" >&2
            exit 1
        fi
        python3 - "$tmp/input.nbl" "$tmp/err" "$fixture" <<'PY'
import json
import sys
from pathlib import Path

source = Path(sys.argv[1]).read_bytes()
error = json.loads(Path(sys.argv[2]).read_bytes())
context = (sys.argv[3], error)
assert error["code"] == "E110" and error["help"], context
# Each fixture names its invalid argument stale and identifies the last reset.
for span, token in [(error, b"stale"), (error["related"], b"arena_reset")]:
    start = source.rindex(token)
    assert (span["start"], span["end"]) == (start, start + len(token)), context
PY
    done
done
echo 'Both compiler generations passed arena borrow checks'
