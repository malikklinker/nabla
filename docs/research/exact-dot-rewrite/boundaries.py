"""Compare full-length MLIR executions at every four-term block end."""
import os
from pathlib import Path
from struct import iter_unpack
from subprocess import PIPE, run
from tempfile import TemporaryDirectory

from check import BLOCKED, HERE, HI, LO, SERIAL, cases, oracle

TRACE = (HERE / "trace.mlir").read_text()


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"expected one occurrence of {old!r}")
    return source.replace(old, new)


def module(a, b, kernel):
    # Observe the values actually yielded, without changing either recurrence.
    serial = replace_once(
        SERIAL, "scf.yield %next : i128",
        """%end = arith.addi %i, %step : index
    func.call @record(%end, %next) : (index, i128) -> ()
    scf.yield %next : i128""",
    )
    blocked = replace_once(
        kernel, "scf.yield %combined : i128",
        """func.call @record(%end, %combined) : (index, i128) -> ()
    scf.yield %combined : i128""",
    )
    ty = f"memref<{len(a)}xi32>"
    return TRACE + (serial + blocked).replace("memref<2xi32>", ty) + f"""
memref.global "private" constant @a : {ty} = dense<{a}>
memref.global "private" constant @b : {ty} = dense<{b}>
func.func @main() {{
  %a = memref.get_global @a : {ty}
  %b = memref.get_global @b : {ty}
  %final = arith.constant 0 : index
  %s = func.call @dot(%a, %b) : ({ty}, {ty}) -> i128
  func.call @record(%final, %s) : (index, i128) -> ()
  %t = func.call @blocked(%a, %b) : ({ty}, {ty}) -> i128
  func.call @record(%final, %t) : (index, i128) -> ()
  return
}}
"""


def execute(source):
    lowered = run(
        ["mlir-opt", "--convert-scf-to-cf", "--convert-to-llvm",
         "--reconcile-unrealized-casts"],
        input=source.encode(), stdout=PIPE, check=True,
    )
    result = run(
        ["mlir-cpu-runner", "-e", "main", "-entry-point-result=void"],
        input=lowered.stdout, stdout=PIPE, check=True,
    )
    return [(end, int.from_bytes(value, "little", signed=True))
            for end, value in iter_unpack("<B16s", result.stdout)]


def compare(exe, a, b, kernel=BLOCKED, wrong=None):
    n = len(a)
    serial = [(k, oracle(exe, a[:k], b[:k])) for k in range(1, n + 1)]
    final = (0, serial[-1][1] if n else oracle(exe, [], []))
    records = execute(module(a, b, kernel))
    blocked = records[n + 1:]
    if records[:n + 1] != serial + [final] or not blocked or blocked[-1] != final:
        raise AssertionError(("serial or final mismatch", a, b, records))

    expected = [records[k - 1] for k in range(1, n + 1) if k % 4 == 0 or k == n]
    actual = blocked[:-1]
    if wrong is None:
        if actual != expected:
            raise AssertionError((a, b, expected, actual))
    elif actual == expected or actual != wrong:
        raise AssertionError(("ineffective control", expected, wrong, actual))
    else:
        print(f"N={n} rejected {actual} vs {expected}, both returned {final[1]}")
    return len(actual)


def main():
    swap = [LO] * 8, [LO, LO, 0, 0, HI, HI, 2, 0]
    tail = [1] * 10, [1, 2, 3, 4, 5, 6, 7, 8, 9, -9]
    middle = [1] * 13, [0, 1, 2, 3, 7, 4, 5, 6, -7, 7, 8, 9, 0]
    with TemporaryDirectory() as tmp:
        exe = Path(tmp) / "dot"
        run([os.environ.get("CXX", "g++"), "-std=c++17", "-O2",
             HERE.parents[2] / "dot.cpp", "-o", exe], check=True)
        inputs = [*cases(), swap, tail, middle]
        total = sum(compare(exe, a, b) for a, b in inputs)
        print(f"{len(inputs)} cases matched at {total} block boundaries and all returns")

        # Only for N=8. Exchange the two complete blocks of pairs.
        swapped = replace_once(
            BLOCKED, "%x = memref.load %a[%i]",
            """%j = arith.xori %i, %four : index
      %x = memref.load %a[%j]""",
        )
        swapped = replace_once(swapped, "%b[%i]", "%b[%j]")
        compare(exe, *swap, swapped, [(4, -(2**63)), (8, 0)])

        # Only for N=10. Removing the cancelling tail also removes its event.
        short = replace_once(
            BLOCKED, "%sum = scf.for %base = %start to %n",
            """%full = arith.constant 8 : index
  %sum = scf.for %base = %start to %full""",
        )
        compare(exe, *tail, short, [(4, 10), (8, 36)])

        # Skip the first pair of each block. Only the second boundary changes.
        skipped = replace_once(
            BLOCKED, "%part = scf.for %i = %base",
            """%from = arith.addi %base, %one : index
    %part = scf.for %i = %from""",
        )
        compare(exe, *middle, skipped, [(4, 6), (8, 21), (12, 45), (13, 45)])


if __name__ == "__main__":
    main()
