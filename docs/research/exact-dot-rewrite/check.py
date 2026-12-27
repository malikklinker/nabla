"""Compare the serial and four-term MLIR reductions with Python and dot.cpp."""
import os
from pathlib import Path
from random import Random
from subprocess import PIPE, run
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
SERIAL = (HERE.parent / "mlir/dot.mlir").read_text()
BLOCKED = (HERE / "blocked.mlir").read_text()
LO, HI = -(2**31), 2**31 - 1
TWO = [LO] * 2, [LO] * 2
CANCEL = [LO] * 7, [LO, LO, 0, 0, HI, HI, 2]
TAIL = [1] * 5, [0, 0, 0, 0, 7]


def cases():
    yield TWO
    yield CANCEL
    yield TAIL
    yield [LO] * 16, [LO] * 16
    yield [LO] * 16, [HI] * 16
    rng = Random(47)
    for n in range(17):
        yield [rng.randint(LO, HI) for _ in range(n)], [
            rng.randint(LO, HI) for _ in range(n)
        ]


def oracle(exe, a, b):
    expected = sum(x * y for x, y in zip(a, b, strict=True))
    args = [",".join(map(str, v)) for v in (a, b)]
    result = run([exe, *args], capture_output=True, check=True)
    if result.stderr or result.stdout != f"{expected}\n".encode():
        raise AssertionError((args, expected, result.stdout, result.stderr))
    return expected


def compare(a, b, kernel, expected, alternative, *, observer=None):
    ty = f"memref<{len(a)}xi32>"
    source = (SERIAL + kernel).replace("memref<2xi32>", ty) + f"""
memref.global "private" constant @a : {ty} = dense<{a}>
memref.global "private" constant @b : {ty} = dense<{b}>
func.func @main() -> i32 {{
  %a = memref.get_global @a : {ty}
  %b = memref.get_global @b : {ty}
  %s = func.call @dot(%a, %b) : ({ty}, {ty}) -> i128
  %t = func.call @blocked(%a, %b) : ({ty}, {ty}) -> i128
  %want = arith.constant {expected} : i128
  %other = arith.constant {alternative} : i128
  %serial = arith.cmpi eq, %s, %want : i128
  %exact = arith.cmpi eq, %t, %want : i128
  %predicted = arith.cmpi eq, %t, %other : i128
  %both = arith.andi %serial, %predicted : i1
  %status = arith.extui %exact : i1 to i32
  %error = arith.constant 2 : i32
  %result = arith.select %both, %status, %error : i32
  return %result : i32
}}
"""
    passes = "convert-scf-to-cf,convert-to-llvm,reconcile-unrealized-casts"
    command = ["mlir-opt"]
    if observer is not None:
        command.append(f"--load-pass-plugin={observer}")
        passes = "observe-blocked," + passes
    lowered = run(
        [*command, f"--pass-pipeline=builtin.module({passes})"],
        input=source, text=True, stdout=PIPE,
        stderr=PIPE if observer is not None else None,
    )
    if lowered.returncode and lowered.stderr:
        raise RuntimeError(lowered.stderr)
    lowered.check_returncode()
    result = run(
        ["mlir-cpu-runner", "-e", "main", "-entry-point-result=i32"],
        input=lowered.stdout, text=True, check=True, stdout=PIPE,
    )
    if result.stdout.strip() != str(int(expected == alternative)):
        raise AssertionError((a, b, expected, alternative, result.stdout))
    return lowered.stderr


def main():
    # Discard the high bits of each block before the wide combine.
    narrow = BLOCKED.replace(
        "%combined = arith.addi %acc, %part",
        """%bits = arith.trunci %part : i128 to i64
    %signed = arith.extsi %bits : i64 to i128
    %combined = arith.addi %acc, %signed""",
    )
    drop_tail = BLOCKED.replace(
        "%sum = scf.for %base = %start to %n",
        """%tail = arith.remui %n, %four : index
  %full = arith.subi %n, %tail : index
  %sum = scf.for %base = %start to %full""",
    )
    with TemporaryDirectory() as tmp:
        exe = Path(tmp) / "dot"
        run([os.environ.get("CXX", "g++"), "-std=c++17", "-O2",
             HERE.parents[2] / "dot.cpp", "-o", exe], check=True)
        for count, (a, b) in enumerate(cases(), 1):
            expected = oracle(exe, a, b)
            compare(a, b, BLOCKED, expected, expected)
        print(f"{count} serial and blocked results matched Python and dot.cpp")
        for name, kernel, (a, b), wrong in [
            ("narrow", narrow, TWO, -(2**63)),
            ("narrow", narrow, CANCEL, -(2**64)),
            ("drop tail", drop_tail, TAIL, 0),
        ]:
            expected = oracle(exe, a, b)
            if wrong == expected:
                raise AssertionError("control needs a distinguishing input")
            compare(a, b, kernel, expected, wrong)
            print(f"{name} N={len(a)} returned {wrong} instead of {expected}")


if __name__ == "__main__":
    main()
