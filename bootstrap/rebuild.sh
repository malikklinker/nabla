#!/bin/sh
# Run in an exported kit. Keep the original seed separate from each rebuild.
set -eu
unset NABLA_LIBRARY NABLA_DIAGNOSTICS
case "$#:${1-}" in
    1:--verify) verify=yes ;;
    0:) verify=no ;;
    *) echo 'usage: sh rebuild.sh [--verify]' >&2; exit 2 ;;
esac
# mv would silently place a binary inside an existing directory.
for output in nablac nabla-ir; do
    if [ -d "$output" ]; then
        echo "Cannot install $output: destination is a directory" >&2
        exit 1
    fi
done
work=$(mktemp -d ./build.XXXXXXXX)
trap 'rm -rf "$work"' EXIT
compile() {
    "${CC:-cc}" -std=gnu11 -O1 -Wall -Werror -Wshadow -Wno-overflow -fwrapv \
        -include runtime.h "$1" -o "$2"
}
compile compiler.c "$work/seed"
"$work/seed" < compiler.nbl > "$work/first.c"
if [ "$verify" = yes ] && ! cmp compiler.c "$work/first.c"; then
    echo 'Released compiler.c does not match the regenerated C' >&2
    exit 1
fi
compile "$work/first.c" "$work/first"
"$work/first" < compiler.nbl > "$work/second.c"
compile "$work/second.c" "$work/second"
"$work/second" < compiler.nbl > "$work/third.c"
cmp "$work/second.c" "$work/third.c"
"$work/first" < ir.nbl > "$work/first-ir.c"
"$work/second" < ir.nbl > "$work/second-ir.c"
cmp "$work/first-ir.c" "$work/second-ir.c"
compile "$work/second-ir.c" "$work/ir"
mv "$work/second" nablac
mv "$work/ir" nabla-ir
echo 'Verified compiler fixed point and matching IR tool builds'
