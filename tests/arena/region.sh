# Exercise bundled imports through the same loader as the command line.
python3 tools/modules.py tests/arena/region.nbl > "$tmp/region.nbl"
for compiler in "$tmp/first" "$tmp/second"; do
    translate "$compiler" "$tmp/region.nbl"
    "$tmp/program" </dev/null > "$tmp/actual"
    printf 'AAL.L.L..' | cmp - "$tmp/actual"
    cp "$tmp/program.c" "$compiler.region.c"
    for fixture in tests/arena/region-fail/*.nbl; do
        case "${fixture##*/}" in
            assign.nbl|return.nbl|reference.nbl) code=E112 ;;
            protocol.nbl) code=E111 ;;
            opaque-*.nbl) code=E113 ;;
            allocator.nbl|write-ref.nbl) code=E020 ;;
            scope.nbl) code=E010 ;;
            *) exit 1 ;;
        esac
        python3 tools/modules.py "$fixture" > "$tmp/rejected.nbl"
        status=0
        NABLA_DIAGNOSTICS=1 "$compiler" < "$tmp/rejected.nbl" >/dev/null 2>"$tmp/error" || status=$?
        [[ $status == 1 ]] || { echo "expected rejection of $fixture" >&2; exit 1; }
        python3 - "$tmp/error" "$code" "$tmp/rejected.nbl" <<'PY'
import json
import sys
from pathlib import Path
error = json.loads(Path(sys.argv[1]).read_bytes())
assert error["code"] == sys.argv[2], error
if error["code"] == "E112":
    source = Path(sys.argv[3]).read_bytes()
    note = error["related"]
    assert source[note["start"]:note["end"]] == b"scratch", error
    assert source[error["start"]:error["end"]].startswith(b"try region_"), error
PY
    done
done
cmp "$tmp/first.region.c" "$tmp/second.region.c"
echo 'Both compiler generations passed lexical region checks'
