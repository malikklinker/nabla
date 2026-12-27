"""Replay changing shapes in one CPU JIT invocation of the dynamic pilot."""
import os
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory

from check import dynamic, here, high, jit, low, oracle


def replay(kernel, cases):
    # One unspecialized callee. Return the last failing call number, or zero.
    globals_ = []
    body = ["func.func @main() -> i32 {", "  %result0 = arith.constant 0 : i32"]
    for i, (a, b, (status, total, visits)) in enumerate(cases, 1):
        for name, values in (("a", a), ("b", b)):
            key = f"{name}{i}"
            ty = f"memref<{len(values)}xi32>"
            globals_.append(f'memref.global "private" constant @{key} : {ty} = dense<{values}>')
            body.append(f"  %{key} = memref.get_global @{key} : {ty}")
            body.append(f"  %{key}d = memref.cast %{key} : {ty} to memref<?xi32>")
        body.append(f"""
  %s{i}, %v{i}, %n{i} = func.call @dynamic_dot(%a{i}d, %b{i}d)
      : (memref<?xi32>, memref<?xi32>) -> (i32, i128, i32)
  %status{i} = arith.constant {status} : i32
  %sum{i} = arith.constant {total} : i128
  %visits{i} = arith.constant {visits} : i32
  %code{i} = arith.cmpi eq, %s{i}, %status{i} : i32
  %value{i} = arith.cmpi eq, %v{i}, %sum{i} : i128
  %count{i} = arith.cmpi eq, %n{i}, %visits{i} : i32
  %both{i} = arith.andi %code{i}, %value{i} : i1
  %ok{i} = arith.andi %both{i}, %count{i} : i1
  %index{i} = arith.constant {i} : i32
  %result{i} = arith.select %ok{i}, %result{i-1}, %index{i} : i32""")
    body.append(f"  return %result{len(cases)} : i32\n}}")
    return int(jit("\n".join([kernel, *globals_, *body])))


def carry(arg, zero, result, ty, index):
    # Both %start (0) and the guarded %end (0..16) are safe on errors.
    table = f"memref<17x{ty}>"
    source = f'memref.global "private" @last : {table} = dense<0>\n' + dynamic
    source = source.replace("  %sum, %visits =", f"""  %last = memref.get_global @last : {table}
  %old = memref.load %last[{index}] : {table}
  %sum, %visits =""")
    source = source.replace(f"{arg} = {zero}", f"{arg} = %old")
    return source.replace("  return %status", f"""  memref.store {result}, %last[{index}] : {table}
  return %status""")


def control(kernel, cases, wrong):
    *prefix, (a, b, _) = cases
    if (any(replay(kernel, [case]) for case in cases)
            or replay(kernel, cases) != len(cases)
            or replay(kernel, [*prefix, (a, b, wrong)])):
        raise SystemExit(f"expected only the joint replay to expose {wrong} on call {len(cases)}")
    print(f"Isolated calls passed, joint replay rejected {wrong} on call {len(cases)}")


def main():
    full, over = [low] * 16, [high] * 17
    maximum = full, full
    mismatch = [3, -2], [2, 3, 7]
    cancel = [3, -2], [2, 3]
    empty = [], []
    inputs = [maximum, mismatch, (full, [high] * 16), empty, cancel,
              (full, over), (over, full), (over, over), maximum, empty,
              ([3, -2], [-1, 2]), cancel, mismatch, maximum]
    cases = []
    with TemporaryDirectory() as tmp:
        pilot = Path(tmp) / "dot"
        run([os.environ.get("CXX", "g++"), "-std=c++17", "-O2",
             here.parents[2] / "dot.cpp", "-o", pilot], check=True)
        for a, b in inputs:
            status, total = oracle(pilot, a, b)
            cases.append((a, b, (status, total, 0 if status else len(a))))

    failed = replay(dynamic, cases)
    if failed:
        raise SystemExit(f"call {failed} disagreed with {cases[failed-1]}")
    print(f"{len(cases)} calls matched status, i128 sum and visits in one JIT run")
    stale_sum = carry("%acc", "%zero", "%sum", "i128", "%end")
    stale_count = carry("%count", "%zero32", "%visits", "i32", "%start")
    control(stale_sum, cases[:3], (0, 2**35, 16))
    control(stale_count, cases[:2], (3, 0, 16))


if __name__ == "__main__":
    main()
