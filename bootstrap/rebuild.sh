#!/bin/sh
# Run in an exported kit. Keep the original seed separate from each rebuild.
set -eu
unset NABLA_LIBRARY NABLA_DIAGNOSTICS
case "${1-}" in
    --verify) verify=yes ;;
    '') verify=no ;;
    *) echo 'usage: sh rebuild.sh [--verify]' >&2; exit 2 ;;
esac
work=$(mktemp -d ./build.XXXXXXXX)
trap 'rm -rf "$work"' EXIT
compile() {
    "${CC:-cc}" -std=gnu11 -O1 -Wall -Werror -Wshadow -Wno-overflow -fwrapv \
        -include runtime.h "$1" -o "$2"
}
compile compiler.c "$work/seed"
"$work/seed" < compiler.nbl > "$work/first.c"
if [ "$verify" = yes ]; then cmp compiler.c "$work/first.c"; fi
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
