# Sourced by ./nabla test.
(
mkdir "$tmp/source"
cp compiler/scanner.nbl tests/storage/{source,lookahead}.nbl "$tmp/source/"
python3 tools/modules.py "$tmp/source/source.nbl" > "$tmp/source.nbl"
python3 tools/modules.py "$tmp/source/lookahead.nbl" > "$tmp/lookahead.nbl"
printf 'a_9 Z99\t\r\n//abcdef\f\n\377Q' > "$tmp/source.in"
for compiler in "$tmp/first" "$tmp/second"; do
    translate "$compiler" "$tmp/source.nbl"
    "$tmp/program" < "$tmp/source.in" > "$tmp/source.out"
    printf n_a_9 | cmp - "$tmp/source.out"
    cp "$tmp/program.c" "$compiler.source.c"

    translate "$compiler" "$tmp/lookahead.nbl"
    printf '//\n \t//a\rb\n/ //' | "$tmp/program"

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
word out of bounds|load64(h, 0);
word out of bounds|bytes_resize(h, 8); store64(h, 1, 0);
word out of bounds|store64(h, 0 - 1, 0);
invalid source span|source_slice(1, 0);
too many buffers|var i = 1; while (i < 9) { bytes_new(0); i = i + 1; }
CASES
done
cmp "$tmp/first.source.c" "$tmp/second.source.c"
)
echo 'Both compiler generations passed storage checks'
