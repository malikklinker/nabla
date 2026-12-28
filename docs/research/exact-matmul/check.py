"""Compare every serial and tiled output with Python integers and the dot pilot."""
import os
from pathlib import Path
from struct import iter_unpack
from subprocess import PIPE, run
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
KERNELS = (HERE / "kernels.mlir").read_text()
TRACE = (HERE.parent / "exact-dot-rewrite/trace.mlir").read_text()
LO, HI = -(2**31), 2**31 - 1


def pattern(m, k, n):
    a = [[(-1)**(i + p) * (10 * i + p + 1) for p in range(k)] for i in range(m)]
    b = [[5 * p - 7 * j + 2 for j in range(n)] for p in range(k)]
    return a, b, n


def cases():
    yield pattern(3, 7, 5)
    yield pattern(5, 6, 2)
    yield pattern(2, 5, 4)
    yield pattern(2, 0, 3)
    # The corner cell gets 2^64 solely from the last four products.
    yield [[1] * 16, [HI] * 16, [0] * 12 + [LO] * 4], [[HI, LO]] * 16, 2
    yield [[LO] * 16], [[LO, HI]] * 16, 2


def reference(exe, a, b, n):
    # Include n explicitly so there are still n empty columns when K = 0.
    values = []
    for row in a:
        for j in range(n):
            column = [line[j] for line in b]
            value = sum(x * y for x, y in zip(row, column, strict=True))
            args = [",".join(map(str, v)) for v in (row, column)]
            result = run([exe, *args], capture_output=True, check=True)
            if result.stderr or result.stdout != f"{value}\n".encode():
                raise AssertionError((args, value, result.stdout, result.stderr))
            values.append(value)
    return values


def module(a, b, n, duplicate):
    m, k = len(a), len(b)
    if k > 16 or any(len(r) != k for r in a) or any(len(r) != n for r in b):
        raise ValueError("incompatible dot fixture")
    if duplicate and not m == k == n:
        raise ValueError("duplicate input control needs square operands")
    left, right = f"memref<{m}x{k}xi32>", f"memref<{k}x{n}xi32>"
    out = f"memref<{m}x{n}xi128>"
    args = "(memref<?x?xi32>, memref<?x?xi32>, memref<?x?xi128>) -> ()"
    return KERNELS + TRACE + f"""
memref.global "private" constant @a : {left} = dense<{a if k else ''}>
memref.global "private" constant @b : {right} = dense<{b if k else ''}>
func.func @main() {{
  %left = memref.get_global @a : {left}
  %right = memref.get_global @b : {right}
  %a = memref.cast %left : {left} to memref<?x?xi32>
  %b = memref.cast %right : {right} to memref<?x?xi32>
  %s = memref.alloca() : {out}
  %t = memref.alloca() : {out}
  %sentinel = arith.constant {2**70} : i128
  linalg.fill ins(%sentinel : i128) outs(%s : {out})
  linalg.fill ins(%sentinel : i128) outs(%t : {out})
  %serial = memref.cast %s : {out} to memref<?x?xi128>
  %named = memref.cast %t : {out} to memref<?x?xi128>
  func.call @serial(%a, %b, %serial) : {args}
  func.call @named(%a, {'%a' if duplicate else '%b'}, %named) : {args}
  %start = arith.constant 0 : index
  %one = arith.constant 1 : index
  %m = arith.constant {m} : index
  %n = arith.constant {n} : index
  scf.for %i = %start to %m step %one {{
    scf.for %j = %start to %n step %one {{
      %x = memref.load %s[%i, %j] : {out}
      %y = memref.load %t[%i, %j] : {out}
      func.call @record(%start, %x) : (index, i128) -> ()
      func.call @record(%one, %y) : (index, i128) -> ()
    }}
  }}
  return
}}
"""


def transform(source, library):
    return run(
        ["mlir-opt", f"--transform-preload-library=transform-library-paths={library}",
         "--transform-interpreter", "--convert-linalg-to-loops"],
        input=source.encode(), stdout=PIPE, check=True,
    ).stdout


def jit(loops):
    # Catch a silent no-op match on this fixture before running the same IR.
    if loops.count(b"memref.subview") != 3:
        raise AssertionError("expected tiled A, B and C views")
    lowered = run(
        ["mlir-opt", "--expand-strided-metadata", "--lower-affine",
         "--convert-scf-to-cf", "--convert-to-llvm", "--reconcile-unrealized-casts"],
        input=loops, stdout=PIPE, check=True,
    )
    result = run(
        ["mlir-cpu-runner", "-e", "main", "-entry-point-result=void"],
        input=lowered.stdout, stdout=PIPE, check=True,
    )
    return [(tag, int.from_bytes(data, "little", signed=True))
            for tag, data in iter_unpack("<B16s", result.stdout)]


def check(exe, a, b, n, duplicate=False):
    source = module(a, b, n, duplicate)
    serial = reference(exe, a, b, n)
    tiled = reference(exe, a, a, n) if duplicate else serial
    if duplicate and serial == tiled:
        raise AssertionError("control must distinguish A and B")
    records = jit(transform(source, HERE / "tile.mlir"))
    shape = len(a), len(b), n
    compare(records, serial, tiled, shape)
    print(f"M,K,N={shape} checked {len(serial)} cells, "
          f"first pair {records[:2]}, last pair {records[-2:]}")


def compare(records, serial, tiled, shape):
    expected = [record for x, y in zip(serial, tiled, strict=True)
                for record in ((0, x), (1, y))]
    if records != expected:
        raise AssertionError((shape, expected, records))


def build_pilot(tmp):
    exe = Path(tmp) / "dot"
    run([os.environ.get("CXX", "g++"), "-std=c++17", "-O2",
         HERE.parents[2] / "dot.cpp", "-o", exe], check=True)
    return exe


def main():
    with TemporaryDirectory() as tmp:
        exe = build_pilot(tmp)
        for case in cases():
            check(exe, *case)
        square = pattern(5, 5, 5)
        check(exe, *square)
        print("Control with A passed twice to @named only")
        check(exe, *square, duplicate=True)


if __name__ == "__main__":
    main()
