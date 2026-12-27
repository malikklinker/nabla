"""Compare typed readback of the submitted kernel with exact CPU observations."""
import os
import sys
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory

import check
import pairs
from boundaries import replace_once
from check import BLOCKED, HERE, LO, oracle

# All three inputs use exactly the same specialization. In the first block
# 3 + 2 + 21 + 4 = 1 + 4 + 9 + 16, with no corresponding products equal.
A = [1, 2, 3, 4] + [LO] * 4
HIDDEN = A, [3, 1, 7, 1] + [LO] * 4
SPARSE = [0] * 7 + [LO], [0] * 7 + [LO]
EXPOSED = A, [3, 1, 7, 1, LO, LO, 0, 0]
HIGH = 2**63


def readback(reader, kernel, n, expected):
    source = kernel.replace("memref<2xi32>", f"memref<{n}xi32>")
    result = run([reader, "-"], input=source, capture_output=True, text=True)
    if expected == "unsupported":
        ok = result.returncode == 2 and result.stderr.startswith("unsupported:")
    else:
        status = int(expected != "match")
        message = "different edge: " + expected if status else expected
        ok = result.returncode == status and result.stdout == message + "\n"
    if not ok:
        raise AssertionError((expected, result, source))
    return source


def controls():
    # Expected edge, original text, replacement, masking input, predicted result.
    yield "extensions", "extsi %y", "extsi %x", HIDDEN, 30 + 2 * HIGH
    yield "extensions", "extsi %x", "extsi %y", SPARSE, 60 + HIGH
    yield "multiply", "%wide_x, %wide_y", "%wide_x, %wide_x", HIDDEN, 30 + 2 * HIGH
    yield "multiply", "%wide_x, %wide_y", "%wide_y, %wide_y", SPARSE, 60 + HIGH
    yield "inner init", "%local = %zero", "%local = %acc", SPARSE, 60 + HIGH
    yield "inner update", "%local, %product", "%acc, %product", SPARSE, 8
    yield "inner yield", "yield %next", "yield %product", SPARSE, 4
    yield "combine", "%acc, %part", "%zero, %part", SPARSE, HIGH
    # The existing block probe assumes 'yield %combined'. Run these unprobed.
    yield "outer yield", "yield %combined", "yield %part", None, HIGH
    yield "return", "return %sum", "return %zero", None, 0


def main(reader):
    with TemporaryDirectory() as tmp:
        exe = Path(tmp) / "dot"
        run([os.environ.get("CXX", "g++"), "-std=c++17", "-O2",
             HERE.parents[2] / "dot.cpp", "-o", exe], check=True)
        for count, (a, b) in enumerate(check.cases(), 1):
            kernel = readback(reader, BLOCKED, len(a), "match")
            exact = oracle(exe, a, b)
            check.compare(a, b, kernel, exact, exact)
        print(f"{count} original cases matched readback, Python and dot.cpp")

        n = len(A)
        original = readback(reader, BLOCKED, n, "match")
        for a, b in (HIDDEN, SPARSE, EXPOSED):
            pairs.compare(exe, a, b, original)
            baseline = oracle(exe, a, b)
            check.compare(a, b, original, baseline, baseline)

        exact = oracle(exe, *EXPOSED)
        for edge, old, new, mask, wrong in controls():
            candidate = replace_once(BLOCKED, old, new)
            kernel = readback(reader, candidate, n, edge)
            if mask is not None:
                pairs.compare(exe, *mask, kernel)
                hidden = oracle(exe, *mask)
                check.compare(*mask, kernel, hidden, hidden)
                print(f"{edge} ({new}): trace and return matched on mask")
            if wrong == exact:
                raise AssertionError("ineffective counterexample")
            check.compare(*EXPOSED, kernel, exact, wrong)
            print(f"{edge} ({new}): {wrong} instead of {exact}")

        # Two changed edges compensate. Carry the running prefix through
        # the inner loop, then add zero instead of adding the prefix again.
        carry = replace_once(BLOCKED, "%local = %zero", "%local = %acc")
        carry = replace_once(carry, "%acc, %part", "%zero, %part")
        kernel = readback(reader, carry, n, "inner init")
        check.compare(*EXPOSED, kernel, exact, exact)
        print(f"two compensating changes: {exact}")

        # Commutation, an extra identity, unsigned extension and a late widen.
        for verdict, old, new, result in [
            ("match", "%wide_x, %wide_y", "%wide_y, %wide_x", exact),
            ("unsupported", "scf.yield %next",
             "%id = arith.addi %next, %zero : i128\n      scf.yield %id", exact),
            ("unsupported", "extsi %y", "extui %y", 30 - HIGH),
            ("unsupported", "%product = arith.muli %wide_x, %wide_y : i128",
             "%small = arith.muli %x, %y : i32\n"
             "      %product = arith.extsi %small : i32 to i128", 30),
        ]:
            candidate = replace_once(BLOCKED, old, new)
            kernel = readback(reader, candidate, n, verdict)
            check.compare(*EXPOSED, kernel, exact, result)
            print(f"{verdict} ({new.splitlines()[0]}): {result}")


if __name__ == "__main__":
    main(sys.argv[1])
