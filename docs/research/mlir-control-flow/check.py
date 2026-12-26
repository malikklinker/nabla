"""Optional CPU differential test for the restricted checked-IR examples."""

from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
FIXTURES = ROOT / "tests/ir/design"
INPUTS = (0, 1, 42, -7, -1, 2**32, -(2**32), -(2**63), 2**63 - 1)
FUNCTIONS = ("both", "either", "sequence")


def run(*command, data=b""):
    return subprocess.run(command, cwd=ROOT, input=data,
                          stdout=subprocess.PIPE, check=True).stdout


def expect(label, actual, expected):
    if actual != expected:
        raise SystemExit(f"{label}: got {actual!r}, expected {expected!r}")


def native(tmp):
    # Reuse the source expressions unchanged. Only replace the two test mains.
    source = ""
    for name in ("native.nbl", "ordered.nbl"):
        body, marker, _ = (FIXTURES / name).read_text().partition("fn main()")
        if not marker:
            raise SystemExit(f"missing main in {name}")
        source += body
    source += "fn main() -> i64 {\n"
    for x in INPUTS:
        # Nabla literals end at INT64_MAX and negatives use subtraction.
        arg = f"0 - {-x - 1} - 1" if x < 0 else str(x)
        for fn in FUNCTIONS:
            source += f"    decimal({fn}({arg})); put(10);\n"
    program = tmp / "cases.nbl"
    program.write_text(source + "    return 0;\n}\n")
    return run("./nabla", "run", program)


def build(tmp):
    module = HERE / "branches.mlir"
    run("mlir-opt", module)  # Includes the deliberately eager candidate.
    lowered = run("mlir-opt", module, "--convert-to-llvm", "--reconcile-unrealized-casts")
    ir = run("mlir-translate", "--mlir-to-llvmir", data=lowered)
    obj = tmp / "branches.o"
    run("llc", "-filetype=obj", "-relocation-model=pic", "-o", obj, data=ir)
    exe = tmp / "branches"
    run("cc", "-std=gnu11", "-I.", HERE / "driver.c", obj, "-o", exe)
    return exe


def check(tmp):
    exe = build(tmp)
    reference = native(tmp)
    # Each line is zero or more A/B bytes, the full decimal result and LF.
    expected = b"".join(b"0\nB0\nB0\n" if x == 0 else b"A0\n1\nAB0\n" for x in INPUTS)
    expect("native vs successful IO contract", reference, expected)
    rows = iter(reference.splitlines(keepends=True))
    for x in INPUTS:
        output = run(exe, data=f"{x}\n".encode()).splitlines(keepends=True)
        expect(f"x={x} line count", len(output), len(FUNCTIONS) + 1)
        for fn, actual in zip(FUNCTIONS, output):
            expect(f"{fn}({x})", actual, next(rows))
        expect(f"eager({x})", output[-1], b"A0\n")
        if x == 0:
            print(f"MLIR accepted eager(0) but its output differs: {output[-1]!r} vs both(0) {output[0]!r}")
    print(f"{len(INPUTS) * len(FUNCTIONS)} native and MLIR observations matched the contract")


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        check(Path(directory))
