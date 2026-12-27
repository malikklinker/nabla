"""Check both load indices interleaved with the exact-dot value trace."""
import os
import re
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory

from boundaries import execute, module, replace_once
from check import BLOCKED, HERE, LO, cases, oracle

# @record already uses tag 0 for returns and 1..16 for prefix ends.
LEFT, RIGHT = 17, 18
WITNESS = [3, 3, 2, 1] + [LO] * 4, [5, -5, 4, 8] + [LO] * 4


def instrument(source):
    # Read the index SSA operand from each load *after* kernel mutation.
    # Restrict this probe to the two known straight-line load sites per loop.
    sites = []

    def probe(match):
        load, array, index = match.group(0, 1, 2)
        sites.append(array)
        tag = LEFT if array == "a" else RIGHT
        return load + f"""
      %tag_{array} = arith.constant {tag} : index
      %index_{array} = arith.index_castui {index} : index to i128
      func.call @record(%tag_{array}, %index_{array}) : (index, i128) -> ()"""

    traced = re.sub(r"memref\.load %([ab])\[(%\w+)\] : memref<\d+xi32>$",
                    probe, source, flags=re.MULTILINE)
    if sites != list("abab") or source.count("memref.load") != len(sites):
        raise ValueError("expected exactly one a/b load pair in each kernel")
    return traced


def trace(blocks, prefixes):
    events = []
    for end, pairs in blocks:
        for x, y in pairs:
            events.extend([(LEFT, x), (RIGHT, y)])
        events.append((end, prefixes[end]))
    return events + [(0, prefixes[-1])]


def schedule(n):
    blocks = []
    for base in range(0, n, 4):
        end = min(base + 4, n)
        blocks.append((end, [(i, i) for i in range(base, end)]))
    return blocks


def compare(exe, a, b, kernel=BLOCKED, wrong=None):
    n = len(a)
    prefixes = [oracle(exe, a[:k], b[:k]) for k in range(n + 1)]
    serial = trace([(i + 1, [(i, i)]) for i in range(n)], prefixes)
    blocks = schedule(n)
    expected = trace(blocks, prefixes)
    actual = execute(instrument(module(a, b, kernel)))
    if actual[:len(serial)] != serial:
        raise AssertionError(("serial", a, b, serial, actual))
    blocked = actual[len(serial):]
    if wrong is None:
        if blocked != expected:
            raise AssertionError(("blocked", a, b, expected, blocked))
    else:
        # Only the pairs may differ. Retain every endpoint, sum and return.
        ends = (end for end, _ in blocks)
        predicted = trace(zip(ends, wrong, strict=True), prefixes)
        if blocked == expected or blocked != predicted:
            raise AssertionError(("ineffective control", expected, predicted, blocked))


def reindex(op, arrays):
    kernel = replace_once(
        BLOCKED, "%x = memref.load",
        f"%j = {op} : index\n      %x = memref.load",
    )
    for array in arrays:
        kernel = replace_once(kernel, f"%{array}[%i]", f"%{array}[%j]")
    return kernel


def controls():
    # Only for N=8. Skip products +15 and -15 in the first block.
    skip = replace_once(
        BLOCKED, "%part = scf.for %i = %base",
        """%two = arith.constant 2 : index
    %from = arith.maxui %base, %two : index
    %part = scf.for %i = %from""",
    )
    first = [(0, 0), (1, 1), (2, 2), (3, 3)]
    last = [(4, 4), (5, 5), (6, 6), (7, 7)]
    yield "omit", skip, [first[2:], last]

    # Leave both induction variables alone. All second-block values coincide.
    clamp = "arith.minui %i, %four"
    yield "duplicate", reindex(clamp, "ab"), [first, [(4, 4)] * 4]
    yield "left only", reindex(clamp, "a"), [first, [(4, i) for i in range(4, 8)]]
    yield "right only", reindex(clamp, "b"), [first, [(i, 4) for i in range(4, 8)]]

    # Exact disjoint coverage, but a different order within each full block.
    swap = reindex("arith.xori %i, %one", "ab")
    yield "reorder", swap, [[first[1], first[0], first[3], first[2]],
                            [last[1], last[0], last[3], last[2]]]


def main():
    with TemporaryDirectory() as tmp:
        exe = Path(tmp) / "dot"
        run([os.environ.get("CXX", "g++"), "-std=c++17", "-O2",
             HERE.parents[2] / "dot.cpp", "-o", exe], check=True)
        inputs = [*cases(), WITNESS]
        for a, b in inputs:
            compare(exe, a, b)
        pairs = sum(len(a) for a, _ in inputs)
        ends = sum(len(schedule(len(a))) for a, _ in inputs)
        print(f"{len(inputs)} inputs matched {pairs} pairs per kernel, "
              f"{ends} block ends and all prefix sums and returns")
        for name, kernel, wrong in controls():
            compare(exe, *WITNESS, kernel, wrong)
            print(f"{name}: rejected {wrong} with identical sums and returns")


if __name__ == "__main__":
    main()
