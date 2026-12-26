(
    mkdir -p "$tmp/names/std"
    cp std/names.nbl "$tmp/names/std/"
    cp tests/names/trace.nbl "$tmp/names/"
    python3 tools/modules.py "$tmp/names/trace.nbl" > "$tmp/names/input.nbl"
    # Ar and Ba have equal hashes. The next line supplies one more distinct
    # identifier than will fit in a fresh pool, then repeats the first.
    python3 - >> "$tmp/names/input.nbl" <<'PY'
import sys
print("\n//Ar Ba Ar Ba Arr")
print("//" + "".join("n%05d " % i for i in range(40961)) + "n00000")
tokens = [
    b"a", b"a", b"klj", b"klj",
    b"xAr0000000", b"xBa0000000", b"xAr0000000", b"xBa0000000",
    b"x0000000Ar", b"x0000000Ba", b"x0000000Ar", b"x0000000Ba",
    b"abcdefghiAr000", b"abcdefghiBa000", b"abcdefghiAr000", b"abcdefghiBa000",
    b"abcdefghi000Ar", b"abcdefghi000Ba", b"abcdefghi000Ar", b"abcdefghi000Ba",
    b"x\xc3\xa90000000", b"x\xc2\xba0000000", b"x\xc3\xa90000000", b"x\xc2\xba0000000",
    b"abcdefghi", b"abcdefghi",
    b"abcdefghijk", b"abcdefghijk",
    b"abcdefghijklmnopqrst", b"abcdefghijklmnopqrst",
    b"abcdefghij" * 6 + b"abcd", b"abcdefghij" * 6 + b"abcd",
]
sys.stdout.flush()
sys.stdout.buffer.write(b"//EX " + b" ".join(tokens) + b"\n")
sys.stdout.buffer.write(b"//B5 abcAr abcBa abcAr abcBa abcdAr abcdBa abcdAr abcdBa\n")
PY
    for compiler in "$tmp/first" "$tmp/second"; do
        translate "$compiler" "$tmp/names/input.nbl"
        "$tmp/program" < "$tmp/names/input.nbl" > "$tmp/names/output"
        cmp /dev/null "$tmp/names/output"
    done
)
echo 'Both compiler generations passed source name checks'
