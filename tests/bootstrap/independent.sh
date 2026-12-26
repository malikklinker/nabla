#!/usr/bin/env bash
# No Git metadata, Rust translator or legacy snapshot in the copied tree.
set -euo pipefail
unset NABLA_LIBRARY NABLA_DIAGNOSTICS
cd "$(dirname "$0")/../.."
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir "$work/bootstrap"
cp -R nabla compiler std tools "$work/"
cp bootstrap/{seed.py,modern.nbl,runtime.h,rebuild.sh,kit.md} "$work/bootstrap/"
python3 tools/modules.py examples/scalar.nbl > "$work/scalar.nbl"
cp tests/ir/scalar.expected "$work/"
cd "$work"
mkdir blocked
for tool in git rustc; do ln -s /bin/false "blocked/$tool"; done
export PATH="$work/blocked:$PATH"
./nabla bootstrap --export '-release kit'
mv -- '-release kit' kit
if ./nabla bootstrap --export kit 2> error; then exit 1; fi
grep -q 'File exists' error
echo '// changed' >> bootstrap/modern.nbl
if ./nabla bootstrap --verify 2> error; then exit 1; fi
grep -q 'snapshot missing or changed' error
rm bootstrap/modern.nbl
if ./nabla bootstrap --verify 2> error; then exit 1; fi
grep -qx 'Modern compiler snapshot missing or changed' error
(
    cd kit
    # Only the checkout needs Python.
    mkdir blocked
    for tool in python python3; do ln -s /bin/false "blocked/$tool"; done
    export PATH="$PWD/blocked:$PATH"
    # An empty argument must not hide a request for verification.
    status=0
    sh rebuild.sh '' --verify 2> error || status=$?
    test "$status" = 2
    grep -q '^usage:' error
    for output in nablac nabla-ir; do
        mkdir "$output"
        if sh rebuild.sh --verify 2> error; then exit 1; fi
        grep -q "Cannot install $output: destination is a directory" error
        rmdir "$output"
    done
    # A valid C edit must still fail the release byte comparison.
    cp compiler.c released.c
    echo '/* changed */' >> compiler.c
    if sh rebuild.sh --verify > error 2>&1; then exit 1; fi
    grep -q 'Released compiler.c does not match' error
    test ! -e nablac
    test ! -e nabla-ir
    mv released.c compiler.c
    sh rebuild.sh --verify
    ./nablac < compiler.nbl | cmp compiler.c -
    ./nabla-ir < ../scalar.nbl | diff -u ../scalar.expected -
    echo 'fn main() -> i64 { decimal(42); return 0; }' | ./nablac > example.c
    "${CC:-cc}" -std=gnu11 -fwrapv -include runtime.h example.c -o example
    test "$(./example)" = 42
)
./nabla --seed kit/nablac bootstrap --verify
echo 'Standalone bootstrap passed'
