"""Compare the optional conditional frontend with source and stock MLIR."""
from itertools import product
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

from check import HERE, check_rows, correspondence, jit_module, readback, run, wrap
from corpus import literal, pairs, values

SOURCE = Path("tests/ir/returns.nbl")


def distance(x, y):
    return wrap(abs(x - y))


def cases():
    # Independent source formulas. No compiler output supplies these values.
    for flag, left, right in product(values, repeat=3):
        yield "route", flag, left, right, left if flag else right
    for x, y in pairs:
        yield "distance", x, y, distance(x, y)
        result = (y - x) * y if wrap(x + y) < 0 or not y else -2**63 + int(bool(x and y))
        yield "mixed", x, y, wrap(result)
    yield "folded", 7


def controls(functions, reference, library):
    # Each edit must parse and verify, disagree structurally, then change
    # an observable full i64 result. All these witnesses keep the low byte.
    big = 2**32
    edits = [
        ("^yes, ^no", "^no, ^yes", ("route", 2, big, 0), 0),
        ("cmpi ne, %arg_flag", "cmpi eq, %arg_flag", ("route", 0, big, 0), big),
        ("cmpi ne, %arg_flag", "cmpi ne, %arg_left", ("route", 0, big, 0), big),
        ("func.return %arg_left", "func.return %arg_right", ("route", -1, big, 0), 0),
        ("func.return %arg_right", "func.return %arg_left", ("route", 0, big, 0), big),
        ("func.return %v1", "func.return %arg_x", ("distance", 0, big), 0),
    ]
    wanted = {tuple(call): value for *call, value in cases()}
    for old, new, (name, *args), wrong in edits:
        edited = functions.replace(old, new, 1)
        if readback(edited) == reference:
            raise SystemExit(f"missed edit {old} -> {new}")
        actual = jit_module(edited, [("nabla_" + name, *args)], library)
        right = wanted[(name, *args)]
        if actual != f"{wrong}\n" or wrong == right or (wrong - right) % 256:
            raise SystemExit(f"{new}: got {actual!r}, expected change from {right} to {wrong}")
    print(f"Detected {len(edits)} verifying edits in readback and CPU results")


def shared_error(work, library):
    # Mutate one copy of the common lowering, upstream of both printers.
    compiler = work / "compiler"
    shutil.copytree("compiler", compiler)
    path = compiler / "ir_block.nbl"
    text = path.read_text()
    site = "let index = ir_reserve(builder,encode_op(op));"
    if text.count(site) != 1:
        raise SystemExit("check binary operand site")
    path.write_text(text.replace(site, site + """
    if (encode_op(op) == encode_op(BinaryOp.Subtract)) {
        ir_store(builder,index,offset_of(IrRecord,left),right);
        ir_store(builder,index,offset_of(IrRecord,right),left);
        return IrValue.Temporary(index);
    }"""))
    for backend in ("ir", "mlir"):
        run("./nabla", "build", compiler / f"{backend}_main.nbl", "-o", work / f"bad-{backend}")
    scalar = work / "corpus.nbl"
    ir = run(sys.executable, "tools/modules.py", "--check", work / "bad-ir", scalar)
    mlir = run("tools/emit-mlir", work / "bad-mlir", scalar)
    correspondence(ir, mlir)
    branches = run("tools/emit-mlir", work / "bad-mlir", SOURCE)
    x, y = 2**32, 0
    calls = [("nabla_delta", x, y), ("nabla_distance", x, y)]
    actual = jit_module(mlir + branches, calls, library)
    expected = distance(x, y)
    if actual != f"{y - x}\n{-expected}\n" or expected == -expected:
        raise SystemExit(f"expected two reversed differences, got {actual!r}")
    print(f"Shared reversal passed scalar correspondence but returned {-expected} twice instead of {expected}")


def check(work):
    (work / "corpus.nbl").write_text("fn delta(x: i64, y: i64) -> i64 := x - y;")
    shutil.copyfile(SOURCE, work / SOURCE.name)
    native = work / "native.nbl"
    body = [f"decimal({name}({', '.join(map(literal, args))})); put(10);"
            for name, *args, _ in cases()]
    native.write_text("use returns;\nfn main() -> i64 {\n" + "\n".join(body) + "\nreturn 0; }")
    library = work / "report.so"
    run(os.environ.get("CC", "cc"), "-shared", "-fPIC", HERE / "report.c", "-o", library)
    run("bash", HERE / "first.sh", work)
    first = run("tools/emit-mlir", work / "mlir", SOURCE)
    second = run("tools/emit-mlir", SOURCE)
    if first != second:
        raise SystemExit("conditional output differs across generations")
    reference = readback((HERE / "returns.mlir").read_text())
    calls = [("nabla_" + name, *args) for name, *args, _ in cases()]
    for generation, functions, output in [
        ("first", first, (work / "first.out").read_text()),
        ("second", second, run("./nabla", "run", native)),
    ]:
        if readback(functions) != reference:
            raise SystemExit(f"{generation}: conditional readback mismatch")
        check_rows("native", output, cases())
        check_rows("JIT", jit_module(functions, calls, library), cases())
        print(f"{generation}: readback and {len(calls)} native, Python and stock CPU results matched")
    controls(second, reference, library)
    shared_error(work, library)


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        check(Path(directory))
