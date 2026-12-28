"""Optional warm, single-thread CPU comparison for the guarded width fixtures."""
from pathlib import Path
from statistics import median, quantiles
from tempfile import TemporaryDirectory

from check import HI, LO, pattern
from guarded import CELL, STATUS, caller
from widths import execute, kernels, link

TIME = 7
# Linux x86-64 glibc clock() reports process CPU microseconds.
BATCH = """
func.func private @clock() -> i64
func.func @batch(%a: memref<?x?xi32>, %b: memref<?x?xi32>,
                 %c: memref<?x?xi128>, %mode: i1) -> i32 {
  %zero = arith.constant 0 : index
  %one = arith.constant 1 : index
  %end = arith.constant REPEATS : index
  %warm = func.call @guarded(%a, %b, %c, %mode)
      : (memref<?x?xi32>, memref<?x?xi32>, memref<?x?xi128>, i1) -> i32
  %start = func.call @clock() : () -> i64
  %status = scf.for %i = %zero to %end step %one iter_args(%prev = %warm) -> i32 {
    %code = func.call @guarded(%a, %b, %c, %mode)
        : (memref<?x?xi32>, memref<?x?xi32>, memref<?x?xi128>, i1) -> i32
    %combined = arith.ori %code, %prev : i32
    scf.yield %combined : i32
  }
  %stop = func.call @clock() : () -> i64
  %delta = arith.subi %stop, %start : i64
  %elapsed = arith.extsi %delta : i64 to i128
  %tag = arith.constant 7 : index
  func.call @record(%tag, %elapsed) : (index, i128) -> ()
  return %status : i32
}
"""


def measure(program, expected):
    records = execute(program)
    times = [v for tag, v in records if tag == TIME]
    if (len(times) != 2 or min(times) <= 0
            or [r for r in records if r[0] != TIME] != expected):
        raise AssertionError(("invalid batch", program, times))
    return times


def compare(tmp, objects, m, k, n):
    repeats = 12_000_000 // (m * n * k)
    a, b, _ = pattern(m, k, n)
    a[-1] = [LO] * k
    for row in b:
        row[-2:] = [HI, LO]
    exact = [sum(x * y for x, y in zip(row, col, strict=True))
             for row in a for col in zip(*b, strict=True)]
    expected = [(STATUS, 0), *((CELL, x) for x in exact)] * 2
    main = caller(m, k, k, n, m, n, a, b, [[[2**70] * n] * m] * 2)
    driver = BATCH.replace("REPEATS", str(repeats)) + main.replace("@guarded(", "@batch(")
    programs = link(tmp, driver, objects)
    samples = {name: [] for name in programs}
    for pair in range(16):
        for name in (list(programs) if pair % 2 == 0 else reversed(programs)):
            samples[name].append(measure(programs[name], expected))
    for mode, label in enumerate(("serial", "tiled")):
        wide = [s[mode] / repeats for s in samples["wide"]]
        narrow = [s[mode] / repeats for s in samples["narrow"]]
        ratios = [y / x for x, y in zip(wide, narrow, strict=True)]
        q1, mid, q3 = quantiles(ratios, method="inclusive")
        print((m, k, n), repeats, label, f"median us/call {median(wide):.2f} {median(narrow):.2f}",
              f"paired narrow/wide quartiles {q1:.3f} {mid:.3f} {q3:.3f}")


if __name__ == "__main__":
    with TemporaryDirectory() as work:
        tmp = Path(work)
        objects = kernels(tmp, controls=False)
        for shape in [(31, 7, 35), (64, 16, 96), (127, 15, 131)]:
            compare(tmp, objects, *shape)
