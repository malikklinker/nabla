# Sourced by ./nabla test. Only expand imports, never rewrite generic calls.
(
    python3 tools/modules.py tests/native/client.nbl > "$tmp/client.nbl"
    # At maximum arity the saved last parameter borders the combine alias.
    # Instantiate twice to check both the restored frame and the queue key.
    python3 - > "$tmp/wide.nbl" <<'PYTHON'
params = ", ".join("p%d: T" % i for i in range(250))
args = ", ".join(["8"] + ["0"] * 248 + ["9"])
print("fn add(x: i64, y: i64) -> i64 := x + y;")
print("fn mul(x: i64, y: i64) -> i64 := x * y;")
print("impl Binary<i64> using add; impl Binary<i64> using mul;")
print("fn ends<T: Binary>(%s) -> T := combine(p0, p249);" % params)
print("fn main() -> i64 {")
print("    put(48 + ends<i64 using add>(%s));" % args)
print("    return put(ends<i64 using mul>(%s));" % args)
print("}")
PYTHON
    check_native() {
        translate "$compiler" "$1"
        "$tmp/program" < /dev/null > "$tmp/actual"
        printf '%s' "$2" | diff -u - "$tmp/actual" || {
            echo "unexpected output from $compiler for $1" >&2
            exit 1
        }
        if [[ $compiler == "$tmp/first" ]]; then
            cp "$tmp/program.c" "$tmp/${1##*/}.first.c"
        else
            cmp "$tmp/program.c" "$tmp/${1##*/}.first.c"
        fi
    }
    for compiler in "$tmp/first" "$tmp/second"; do
        check_native "$tmp/client.nbl" ABCD
        check_native "$tmp/wide.nbl" AH
        check_native tests/native/effects.nbl 'ABC}BEF'
        check_native tests/native/fallible.nbl 'baAba!'
        check_native tests/generics/evidence.nbl ''
        check_native tests/native/forward.nbl '9H9'
        check_native tests/native/order.nbl '56'
        check_native tests/native/replay.nbl 'C5BD6CE'
        check_native tests/generics/map.nbl 'AB'
        check_native tests/native/callbacks.nbl 'ABC'
        python3 tests/native/reject.py "$compiler"
    done
)
echo 'Both compiler generations passed native generic checks'
