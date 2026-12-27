"""Compare static and dynamic MLIR with Python integers and the exact pilot."""
import os
from pathlib import Path
from random import Random
from subprocess import PIPE, run
from tempfile import TemporaryDirectory

here = Path(__file__).resolve().parent
kernel = (here / "dot.mlir").read_text()
dynamic = (here / "dynamic.mlir").read_text()
low, high = -(2**31), 2**31 - 1


def cases():
    yield [low] * 2, [low] * 2
    yield [low] * 16, [low] * 16
    yield [low] * 16, [high] * 16
    yield [low] * 4, [low, low, high, high]
    yield [3, -2], [-1, 2]
    rng = Random(19)
    for n in range(17):
        a = [rng.randint(low, high) for _ in range(n)]
        b = [rng.randint(low, high) for _ in range(n)]
        yield a, b


def run_comparison(a, b, expected):
    # Specialize the static shape only. memref.dim supplies the loop bound.
    ty = f"memref<{len(a)}xi32>"
    source = kernel.replace("memref<2xi32>", ty) + f"""
memref.global "private" constant @a : {ty} = dense<{a}>
memref.global "private" constant @b : {ty} = dense<{b}>
func.func @main() -> i32 {{
  %a = memref.get_global @a : {ty}
  %b = memref.get_global @b : {ty}
  %got = func.call @dot(%a, %b) : ({ty}, {ty}) -> i128
  %want = arith.constant {expected} : i128
  %eq = arith.cmpi eq, %got, %want : i128
  %ok = arith.extui %eq : i1 to i32
  return %ok : i32
}}
"""
    return jit(source)


def jit(source):
    lowered = run(
        ["mlir-opt", "--convert-scf-to-cf", "--convert-to-llvm",
         "--reconcile-unrealized-casts"],
        input=source, text=True, check=True, stdout=PIPE,
    )
    result = run(
        ["mlir-cpu-runner", "-e", "main", "-entry-point-result=i32"],
        input=lowered.stdout, text=True, check=True, stdout=PIPE,
    )
    return result.stdout.strip()


def check_static():
    for count, (a, b) in enumerate(cases(), 1):
        expected = sum(x * y for x, y in zip(a, b, strict=True))
        if run_comparison(a, b, expected) != "1":
            raise SystemExit(f"expected {expected} for {a} dot {b}")
        print(f"N={len(a)} matched {expected}")

    # 2**66 and zero agree in the low 64 bits. The comparison must distinguish them.
    if run_comparison([low] * 16, [low] * 16, 0) != "0":
        raise SystemExit("failed to reject a truncated answer")
    print(f"{count} exact results matched and the truncated answer was rejected")


def oracle(pilot, a, b):
    if max(len(a), len(b)) > 16:
        status, total, err = 2, 0, b"invalid input\n"
    elif len(a) != len(b):
        status, total, err = 3, 0, b"shape mismatch\n"
    else:
        status, total, err = 0, sum(x * y for x, y in zip(a, b, strict=True)), b""
    out = b"" if status else f"{total}\n".encode()
    args = [",".join(map(str, vector)) for vector in (a, b)]
    result = run([pilot, *args], capture_output=True)
    if (result.returncode, result.stdout, result.stderr) != (status, out, err):
        raise SystemExit(f"pilot disagrees with Python for {args}: {result}")
    return status, total


def visits(module, a, b, status, total):
    # Only the caller knows the static extents. Return -1 for either disagreement.
    left, right = f"memref<{len(a)}xi32>", f"memref<{len(b)}xi32>"
    source = module + f"""
memref.global "private" constant @a : {left} = dense<{a}>
memref.global "private" constant @b : {right} = dense<{b}>
func.func @main() -> i32 {{
  %a = memref.get_global @a : {left}
  %b = memref.get_global @b : {right}
  %x = memref.cast %a : {left} to memref<?xi32>
  %y = memref.cast %b : {right} to memref<?xi32>
  %status, %sum, %count = func.call @dynamic_dot(%x, %y)
      : (memref<?xi32>, memref<?xi32>) -> (i32, i128, i32)
  %code = arith.constant {status} : i32
  %expected = arith.constant {total} : i128
  %same_code = arith.cmpi eq, %status, %code : i32
  %same_sum = arith.cmpi eq, %sum, %expected : i128
  %ok = arith.andi %same_code, %same_sum : i1
  %failure = arith.constant -1 : i32
  %result = arith.select %ok, %count, %failure : i32
  return %result : i32
}}
"""
    return int(jit(source))


def check_dynamic(pilot):
    # 3*2 + (-2)*3 cancels. Even the wrong loop returns the error placeholder.
    short, long = [3, -2], [2, 3, 7]
    full, over = [low] * 16, [high] * 17
    rejected = [(short, long), (long, short), ([], [1]), ([1], []),
                (full, over), (over, full), (over, over)]
    for count, (a, b) in enumerate([*cases(), *rejected], 1):
        status, total = oracle(pilot, a, b)
        expected = 0 if status else len(a)
        actual = visits(dynamic, a, b, status, total)
        if actual != expected:
            raise SystemExit(f"{a} dot {b}: expected status {status}, sum {total}, "
                             f"visits {expected}, got {actual} (-1 for status/sum error)")
        print(f"lengths {len(a)}/{len(b)}: status {status}, sum {total}, visits {actual}")

    # Omit equality only from the loop guard. Run only with the shorter left
    # operand so even the incorrect loop stays within both buffers.
    mutant = dynamic.replace("arith.select %valid,", "arith.select %bounded,")
    if visits(mutant, short, long, 3, 0) != 2:
        raise SystemExit("expected the wrong guard to preserve status/sum but visit twice")
    print(f"{count} dynamic cases matched. MLIR accepted a wrong guard with 2 extra visits.")


if __name__ == "__main__":
    check_static()
    with TemporaryDirectory() as tmp:
        pilot = Path(tmp) / "dot"
        run([os.environ.get("CXX", "g++"), "-std=c++17", "-O2",
             here.parents[2] / "dot.cpp", "-o", pilot], check=True)
        check_dynamic(pilot)
