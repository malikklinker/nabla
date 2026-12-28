# Sourced by ./nabla test.
(
mkdir "$tmp/source"
cp compiler/scanner.nbl tests/storage/{source,lookahead,literals}.nbl "$tmp/source/"
python3 tools/modules.py "$tmp/source/source.nbl" > "$tmp/source.nbl"
python3 tools/modules.py "$tmp/source/lookahead.nbl" > "$tmp/lookahead.nbl"
python3 tools/modules.py "$tmp/source/literals.nbl" > "$tmp/literals.nbl"
printf 'a_9 Z99\t\r\n//abcdef\f\n\377Q' > "$tmp/source.in"
printf '0 0;9 42 9223372036854775807x "" " ![]~"  //c\n 0"eof"' > "$tmp/literals.in"
python3 -c 'import sys; sys.stdout.buffer.write(b"x" * 1048575 + b"Z")' > "$tmp/limit.in"
{ cat "$tmp/limit.in"; printf x; } > "$tmp/oversized.in"
for compiler in "$tmp/first" "$tmp/second"; do
    translate "$compiler" tests/storage/input_boundary.nbl
    "$tmp/program" < "$tmp/limit.in" > "$tmp/storage.out" 2> "$tmp/storage.err"
    printf AZ | cmp - "$tmp/storage.out"
    cmp /dev/null "$tmp/storage.err"
    status=0
    "$tmp/program" < "$tmp/oversized.in" > "$tmp/storage.out" 2> "$tmp/storage.err" || status=$?
    [[ $status == 74 ]] || { echo "expected exit 74, got $status" >&2; exit 1; }
    printf A | cmp - "$tmp/storage.out"
    printf 'input exceeds 1 MiB or read failed\n' | cmp - "$tmp/storage.err"

    translate "$compiler" "$tmp/source.nbl"
    "$tmp/program" < "$tmp/source.in" > "$tmp/source.out"
    printf n_a_9 | cmp - "$tmp/source.out"
    cp "$tmp/program.c" "$compiler.source.c"

    translate "$compiler" "$tmp/lookahead.nbl"
    printf '//\n \t//a\rb\n/ //' | "$tmp/program"

    translate "$compiler" "$tmp/literals.nbl"
    "$tmp/program" < "$tmp/literals.in"
    cp "$tmp/program.c" "$compiler.literals.c"

    translate "$compiler" tests/storage/format.nbl
    NABLA_REPORT_SPANS=1 "$tmp/program" > "$tmp/format.out" 2> "$tmp/format.err"
    printf '%s' '0/*@0:10*/-9223372036854775808/*@-9223372036854775808:9223372036854775807*/9223372036854775807' |
        cmp - "$tmp/format.out"
    printf 'span -9223372036854775808 9223372036854775807\nspan 0 10\n' | cmp - "$tmp/format.err"

    translate "$compiler" tests/storage/word_boundary.nbl
    "$tmp/program" < /dev/null > "$tmp/storage.out" 2> "$tmp/storage.err"
    cmp /dev/null "$tmp/storage.out"
    cmp /dev/null "$tmp/storage.err"

    translate "$compiler" tests/storage/buffers.nbl
    "$tmp/program" < /dev/null > "$tmp/storage.out" 2> "$tmp/storage.err"
    diff -u /dev/null "$tmp/storage.out"
    diff -u /dev/null "$tmp/storage.err"

    while IFS='|' read -r reason code; do
        printf 'fn main() -> i64 { let h = bytes_new(1); %s bytes_len(h); return 0; }\n' "$code" > "$tmp/storage.nbl"
        translate "$compiler" "$tmp/storage.nbl"
        status=0
        "$tmp/program" < /dev/null > "$tmp/storage.out" 2> "$tmp/storage.err" || status=$?
        if [[ $status != 1 ]]; then
            echo "expected exit 1, got $status for $code" >&2
            exit 1
        fi
        diff -u /dev/null "$tmp/storage.out"
        printf 'E002 storage: %s\n' "$reason" | diff -u - "$tmp/storage.err"
    done <<'CASES'
invalid handle|load64(0, 0 - 1);
invalid handle|store64(h + 1, 9223372036854775807, 0);
invalid handle|bytes_len(0);
invalid handle|bytes_get(h + 1, 0);
invalid handle|bytes_resize(0 - 1, 1);
invalid size|bytes_new(0 - 1);
invalid size|bytes_new(1048577);
invalid size|bytes_resize(h, 0 - 1);
invalid size|bytes_resize(h, 1048577);
invalid size|bytes_resize(h, 9223372036854775807);
index out of bounds|bytes_get(h, 0 - 1);
index out of bounds|bytes_set(h, 0 - 1, 0);
index out of bounds|bytes_get(h, 1);
index out of bounds|bytes_set(h, 1, 0);
index out of bounds|bytes_resize(h, 0); bytes_get(h, 0);
invalid byte|bytes_set(h, 0, 0 - 1);
invalid byte|bytes_set(h, 0, 256);
word out of bounds|bytes_resize(h, 9); store64(h, 1, 42); bytes_resize(h, 8); load64(h, 1);
word out of bounds|bytes_resize(h, 1048576); load64(h, 9223372036854775807);
word out of bounds|load64(h, 0);
word out of bounds|bytes_resize(h, 8); store64(h, 1, 0);
word out of bounds|store64(h, 0 - 1, 0);
invalid source span|source_slice(1, 0);
too many buffers|var i = 1; while (i < 9) { bytes_new(0); i = i + 1; }
CASES
    while IFS='|' read -r kind code expected_start expected_reason input_hex; do
        printf 'use scanner;\nfn main() -> i64 { %s return 0; }\n' "$code" > "$tmp/source/scan_fail.nbl"
        python3 tools/modules.py "$tmp/source/scan_fail.nbl" > "$tmp/scan_fail.nbl"
        translate "$compiler" "$tmp/scan_fail.nbl"
        python3 -c 'import sys; sys.stdout.buffer.write(bytes.fromhex(sys.argv[1]))' "$input_hex" > "$tmp/scan_fail.in"
        status=0
        "$tmp/program" < "$tmp/scan_fail.in" > "$tmp/scan_fail.out" 2> "$tmp/scan_fail.err" || status=$?
        if [[ $status != 1 ]]; then
            echo "expected exit 1, got $status for scanner $kind" >&2
            exit 1
        fi
        diff -u /dev/null "$tmp/scan_fail.out"
        grep -q "^E001 byte $expected_start (.*): $expected_reason\$" "$tmp/scan_fail.err" || {
            echo "unexpected plain diagnostic for scanner $kind (expected byte $expected_start: $expected_reason):" >&2
            cat "$tmp/scan_fail.err" >&2
            exit 1
        }
        status=0
        NABLA_DIAGNOSTICS=1 "$tmp/program" < "$tmp/scan_fail.in" > "$tmp/scan_fail.out" 2> "$tmp/scan_fail.err" || status=$?
        if [[ $status != 1 ]]; then
            echo "expected exit 1 (JSON), got $status for scanner $kind" >&2
            exit 1
        fi
        diff -u /dev/null "$tmp/scan_fail.out"
        python3 -c '
import json, sys
doc = json.load(open(sys.argv[1]))
exp_start, exp_msg = int(sys.argv[2]), sys.argv[3]
assert doc["start"] == exp_start and doc["message"] == exp_msg, (doc, exp_start, exp_msg)
' "$tmp/scan_fail.err" "$expected_start" "$expected_reason"
    done <<'SCAN_FAILS'
leading-00|integer();|0|leading zero|3030
leading-01|integer();|0|leading zero|3031
overflow-8|integer();|18|integer exceeds i64|39323233333732303336383534373735383038
overflow-810|integer();|18|integer exceeds i64|39323233333732303336383534373735383130
overflow-20d|integer();|19|integer exceeds i64|3130303030303030303030303030303030303030
missing-quote|text_arg();|0|expected text literal|616263
eof-quote|text_arg();|1|invalid text|22
eof-abc|text_arg();|4|invalid text|22616263
backslash|text_arg();|2|invalid text|22615c6222
lf|text_arg();|2|invalid text|22610a6222
tab|text_arg();|2|invalid text|2261096222
ctrl-1f|text_arg();|2|invalid text|22611f6222
del-7f|text_arg();|2|invalid text|22617f6222
high-ff|text_arg();|2|invalid text|2261ff6222
SCAN_FAILS
done
cmp "$tmp/first.source.c" "$tmp/second.source.c"
cmp "$tmp/first.literals.c" "$tmp/second.literals.c"
)
echo 'Both compiler generations passed storage checks'
