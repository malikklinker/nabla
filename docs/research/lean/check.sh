#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
lean --version | grep -F 'version 4.19.0,'
output=$(lean Foundations.lean)
grep -F "'imageInKernel' does not depend on any axioms" <<<"$output"
if errors=$(lean Reject.lean 2>&1); then
    echo 'Negative controls unexpectedly compiled' >&2
    exit 1
fi
printf '%s\n' "$errors"
for expected in '2:33: error: type mismatch' "4:0: error: failed to compile 'partial'" \
    '6:4: error: fail to show termination' '10:8: error: (kernel) invalid declaration' \
    '13:31: error: type mismatch'; do
    grep -Fq "Reject.lean:$expected" <<<"$errors"
done
test "$(grep -c ': error:' <<<"$errors")" = 5
