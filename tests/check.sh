#!/usr/bin/env bash
set -eu
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
"${CXX:-g++}" -std=c++17 -Wall -Wextra -O2 dot.cpp -o "$work/dot"
check() {
    local expected=$1 out=$2 err=$3 status=0
    shift 3
    "$work/dot" "$@" >"$work/out" 2>"$work/err" || status=$?
    if [[ $status != "$expected" ]] || ! diff -u <(printf '%s' "$out") "$work/out" || ! diff -u <(printf '%s' "$err") "$work/err"; then
        printf 'Failed with status %s (expected %s) for' "$status" "$expected"
        printf ' %q' "$@"
        printf '\n'
        exit 1
    fi
}
check 0 $'32\n' '' 1,2,3 4,5,6
check 0 $'-7\n' '' 03,-2 -1,2
check 0 $'0\n' '' '' ''
check 0 $'9223372036854775808\n' '' -2147483648,-2147483648 -2147483648,-2147483648
check 3 '' $'shape mismatch\n' 1,2 3
check 2 '' $'invalid input\n' 1,2 2147483648
check 2 '' $'invalid input\n' 1, 2
check 2 '' $'invalid input\n' 1
check 2 '' $'invalid input\n' 1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17 1
echo 'Pilot checks passed'
