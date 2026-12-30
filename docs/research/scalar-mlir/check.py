"""Optional end-to-end check. Pass one source file for correspondence alone."""
from itertools import zip_longest
import operator
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from bridge import Malformed, Unsupported, translate

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(Path("tests/ir").resolve()))
from corpus import expressions, literal, pairs, source


def wrap(n):
    return (int(n) + 2**63) % 2**64 - 2**63


# In corpus order. This oracle reads neither emitted IR nor translated MLIR.
oracles = [
    lambda x, y: x,
    lambda x, y: not x,
    lambda x, y: x + y * (x - 2),
    lambda x, y: x * y - x,
    lambda x, y: x < y or (x == 0 and not y),
    lambda x, y: 2**63,
    operator.add, operator.sub, operator.mul, operator.eq, operator.ne,
    operator.lt, operator.le, operator.gt, operator.ge,
    lambda x, y: bool(x) and bool(y),
    lambda x, y: bool(x) or bool(y),
]
# Also consume a wrapped sum in a predicate and booleans as numbers.
extra = """fn negative(x: i64, y: i64) -> i64 := x + y < 0;
fn flags(x: i64, y: i64) -> i64 := (x && y) + (x < y) * 256;
"""


def cases():
    if len(expressions) != len(oracles):
        raise SystemExit("update the independent corpus oracle")
    functions = [(f"op{i}", f) for i, f in enumerate(oracles)]
    functions.extend([
        ("negative", lambda x, y: wrap(x + y) < 0),
        ("flags", lambda x, y: int(bool(x) and bool(y)) + (x < y) * 256),
    ])
    for name, f in functions:
        for x, y in pairs:
            yield name, x, y, wrap(f(x, y))


def run(*command, data=""):
    # Preserve CR and LF separately for exact output traces.
    return subprocess.run(command, input=data.encode(), check=True,
                          stdout=subprocess.PIPE).stdout.decode()


class Mismatch(ValueError):
    """Both modules verified, but their generic readbacks differ."""


def readback(mlir):
    # No passes. Generic printing numbers SSA values by position, retaining
    # operation properties (including overflow flags), types and every use.
    generic = run("mlir-opt", "--mlir-print-op-generic", data=mlir)
    if not generic.strip():
        raise RuntimeError("mlir-opt returned no module")
    return generic


def correspondence(ir, mlir):
    """Compare the two printers' complete outputs for the same scalar unit."""
    expected = readback(translate(ir, direct=True))
    actual = readback(mlir)
    lines = zip_longest(expected.splitlines(keepends=True), actual.splitlines(keepends=True))
    for line, (want, got) in enumerate(lines, 1):
        if want != got:
            raise Mismatch(f"generic MLIR line {line}: expected {want!r}, got {got!r}")


def jit(ir, calls, library):
    return jit_module(translate(ir), calls, library)


def jit_module(functions, calls, library):
    # Only the caller is synthetic. The experiments supply complete MLIR functions.
    module = [functions, "func.func private @report(i64)", "func.func @main() {"]
    for i, (name, *args) in enumerate(calls):
        values = [f"%a{i}_{j}" for j in range(len(args))]
        types = ", ".join(["i64"] * len(args))
        for value, arg in zip(values, args):
            module.append(f"  {value} = arith.constant {arg} : i64")
        module.extend([
            f"  %r{i} = func.call @{name}({', '.join(values)}) : ({types}) -> i64",
            f"  func.call @report(%r{i}) : (i64) -> ()",
        ])
    module.extend(["  func.return", "}"])
    lowered = run("mlir-opt", "--convert-to-llvm", "--reconcile-unrealized-casts",
                  data="\n".join(module))
    return run("mlir-cpu-runner", "-e", "main", "-entry-point-result=void",
               f"-shared-libs={library}", data=lowered)


def direct_cases():
    yield from cases()
    yield "affine", 2**63 - 1, 3, wrap((2**63 - 1) * 3 + 6)
    for x in (-1, 0, 9, 10):
        yield "in_range", x, int(0 <= x < 10)
    yield "f", 6
    yield "_mlir_f", 3, 2**32, -2, 2**32 + 6


def check_rows(label, output, rows):
    for row, (*call, expected) in zip(output.splitlines(keepends=True), rows, strict=True):
        if row != f"{expected}\n":
            raise SystemExit(f"{label} {call}: got {row!r}, expected {expected}")


def controls(ir, library):
    minimum = "const.i64 -9223372036854775808"
    subtraction = "sub.i64 %x, %y"
    if ir.count(minimum) != 1 or ir.count(subtraction) != 1:
        raise SystemExit("expected one folded minimum and one x - y")
    edited = ir.replace(minimum, "const.i64 0").replace(subtraction, "sub.i64 %y, %x")
    if jit(edited, [("op5", 0, 0), ("op7", 2**32, 0)], library) != "0\n-4294967296\n":
        raise SystemExit("changing the emitted constant or operand order failed to reach the JIT")
    print("Edited minimum and reversed subtraction returned 0 and -4294967296 (low bytes unchanged)")
    for old, new, error in [
        (minimum, "const.i64 9223372036854775808", Malformed),
        ("  ret %x", "  ret %0", Malformed),
        ("  ret %x", "  ret %x\n  ret %x", Malformed),
        ("%0 = not.i64 %x", "%1 = not.i64 %x", Malformed),
        ("not.i64 %x", "not.i64 %0", Malformed),
        ("not.i64 %x", "not.i64 %x, %y", Malformed),
        ("not.i64 %x", "neg.i64 %x", Unsupported),
    ]:
        try:
            translate(ir.replace(old, new, 1))
        except error:
            continue
        raise SystemExit(f"accepted {new!r}")
    print("Rejected six malformed edits and one unsupported opcode")


def direct_controls(ir, mlir):
    renamed = mlir.replace("%arg_x", "%input").replace("%v", "%tmp").replace("%bit", "%pred")
    correspondence(ir, renamed)
    edits = [
        ("subi %arg_x, %arg_y", "subi %arg_y, %arg_x"),
        ("subi %arg_p249,", "subi %arg_p248,"),
        ("func.return %arg_x", "func.return %arg_y"),
        ("func.return %v2", "func.return %v0"),
        ("constant -9223372036854775808", "constant 0"),
        ("cmpi slt,", "cmpi ult,"),
        ("cmpi ne, %arg_x, %zero", "cmpi eq, %arg_x, %zero"),
        ("arith.extui", "arith.extsi"),
        # In op4, %v1 and %zero are distinct definitions of the same zero.
        ("cmpi eq, %arg_y, %zero", "cmpi eq, %arg_y, %v1"),
        ("extui %bit3", "extui %bit0"),
        ("andi %l4, %r4", "andi %l4, %l4"),
        ("muli %arg_x, %arg_scale :", "muli %arg_x, %arg_scale overflow<nsw> :"),
        ("@nabla_f()", "@nabla_f(%unused: i64)"),
        ("@nabla_f()", "@nabla_other()"),
        ("%zero = arith.constant 0 : i64", "%zero = arith.constant 0 : i32"),
        ("func.return %arg_x", "%unused = arith.constant 0 : i64\n  func.return %arg_x"),
    ]
    for old, new in edits:
        edited = mlir.replace(old, new, 1)
        try:
            correspondence(ir, edited)
        except Mismatch:  # A parse or verification failure must fail the test.
            continue
        raise SystemExit(f"missed direct edit {old!r} -> {new!r}")
    print(f"Accepted SSA renaming and rejected {len(edits)} verifying direct edits")


def check(work):
    corpus = work / "corpus.nbl"
    corpus.write_text(source + extra)
    (work / "scalar.nbl").write_bytes(Path("examples/scalar.nbl").read_bytes())
    direct = work / "direct.nbl"
    params = ", ".join(f"p{i}: i64" for i in range(250))
    direct.write_text(f"""use corpus;
use scalar;
fn f() -> i64 := Bias;
fn _mlir_f(zero: i64, v0: i64, bit0: i64) -> i64 := v0 - zero * bit0;
fn wide({params}) -> i64 := p249 - p0;
""")
    native = work / "native.nbl"
    calls = [(name, x, y) for name, x, y, _ in cases()]
    direct_calls = [("nabla_" + name, *args) for name, *args, _ in direct_cases()]
    body = [f"decimal({name}({', '.join(map(literal, args))})); put(10);"
            for name, *args, _ in direct_cases()]
    native.write_text("use direct;\nfn main() -> i64 {\n" + "\n".join(body) + "\nreturn 0; }")
    library = work / "report.so"
    run(os.environ.get("CC", "cc"), "-shared", "-fPIC", HERE / "report.c", "-o", library)
    run("bash", HERE / "first.sh", work)
    first_ir = (work / "first.ir").read_text()
    ir = run("./nabla", "emit-ir", corpus)
    if first_ir != ir:
        raise SystemExit("compiler generations disagree on scalar IR")
    first_direct_ir = run(sys.executable, "tools/modules.py", "--check", work / "ir", direct)
    direct_ir = run("./nabla", "emit-ir", direct)
    if first_direct_ir != direct_ir:
        raise SystemExit("compiler generations disagree on direct unit scalar IR")
    first_mlir = run("tools/emit-mlir", work / "mlir", direct)
    mlir = run("tools/emit-mlir", direct)
    if first_mlir != mlir:
        raise SystemExit("compiler generations disagree on direct MLIR")
    for generation, emitted, reference, functions, output in [
        ("first", first_ir, first_direct_ir, first_mlir, (work / "first.out").read_text()),
        ("second", ir, direct_ir, mlir, run("./nabla", "run", native)),
    ]:
        correspondence(reference, functions)
        print(f"{generation}: direct MLIR readback matched scalar IR")
        check_rows(f"{generation} native", output, direct_cases())
        check_rows(f"{generation} bridge JIT", jit(emitted, calls, library), cases())
        check_rows(f"{generation} direct JIT", jit_module(functions, direct_calls, library), direct_cases())
        print(f"{generation}: {len(direct_calls)} direct and {len(calls)} bridge JIT "
              "i64 results matched native and Python")
    # Changing a valid return edge still verifies and keeps the low byte.
    original = "func.return %arg_x : i64"
    if mlir.count(original) != 1:
        raise SystemExit("expected one direct return of x")
    edited = mlir.replace(original, "func.return %arg_y : i64")
    if jit_module(edited, [("nabla_op0", 2**32, 0)], library) != "0\n":
        raise SystemExit("changed return operand failed to reach the JIT")
    print("Redirecting the direct return changed 4294967296 to 0")
    direct_controls(direct_ir, mlir)
    controls(ir, library)


if __name__ == "__main__":
    if len(sys.argv) == 1:
        with TemporaryDirectory() as directory:
            check(Path(directory))
    elif len(sys.argv) == 2:
        correspondence(run("./nabla", "emit-ir", sys.argv[1]), run("tools/emit-mlir", sys.argv[1]))
        print("Direct MLIR readback matched scalar IR")
    else:
        sys.exit("usage: check.py [FILE]")
