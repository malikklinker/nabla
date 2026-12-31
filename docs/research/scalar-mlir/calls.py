"""Compare generated source calls with positional readback and full signed results."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from check import HERE, check_rows, jit_module, readback, run, wrap
from corpus import literal, pairs
from sites import functions, require


# The same module label in different files does not identify a declaration.
HELPERS = """module shared;
fn diff(x: i64, y: i64) -> i64 := x - y;
fn Diff(x: i64, y: i64) -> i64 := x + y;
fn bias() -> i64 := 7;
"""


def reference(name, params, body, result):
    args = ", ".join(f"%{p}: i64" for p in params)
    return (f"func.func @nabla_{name}({args}) -> i64 {{\n%z = arith.constant 0 : i64\n"
            + "\n".join(body) + f"\nfunc.return %{result} : i64\n}}\n")


def generate(work):
    (work / "corpus.nbl").write_text(HELPERS)
    (work / "more.nbl").write_text("module shared; use corpus; fn shift(x:i64)->i64:=x-bias();")
    source = ["use more; use corpus;"]
    expected = [
        reference("diff", "xy", ["%d = arith.subi %x, %y : i64"], "d"),
        reference("Diff", "xy", ["%s = arith.addi %x, %y : i64"], "s"),
        reference("bias", "", ["%k = arith.constant 7 : i64"], "k"),
        reference("shift", "x", ["%b = func.call @nabla_bias() : () -> i64",
                                 "%s = arith.subi %x, %b : i64"], "s"),
    ]
    rows = []
    for width in (2, 3, 5, 17, 250):
        params = [f"p{i}" for i in range(width)]
        formal = ", ".join(p + ":i64" for p in params)
        source.append(f"fn take{width}({formal})->i64:=p0-{params[-1]};")
        # The first two arguments at width >= 3 are equal but distinct uses.
        args = ["diff(x,y)"] * (width - 1) + ["Diff(y,x)"]
        source.append(f"fn test{width}(x:i64,y:i64)->i64:=shift(take{width}({', '.join(args)}));")
        expected.append(reference(f"take{width}", params,
                                  [f"%r = arith.subi %p0, %p{width-1} : i64"], "r"))
        body = [f"%a{i} = func.call @nabla_diff(%x, %y) : (i64, i64) -> i64"
                for i in range(width - 1)]
        body.append(f"%a{width-1} = func.call @nabla_Diff(%y, %x) : (i64, i64) -> i64")
        operands = ", ".join(f"%a{i}" for i in range(width))
        types = ", ".join(["i64"] * width)
        body.append(f"%t = func.call @nabla_take{width}({operands}) : ({types}) -> i64")
        body.append("%r = func.call @nabla_shift(%t) : (i64) -> i64")
        expected.append(reference(f"test{width}", "xy", body, "r"))
        for x, y in pairs:
            rows.append((f"test{width}", x, y, wrap((x - y) - (y + x) - 7)))
    unit = work / "calls.nbl"
    unit.write_text("\n".join(source))
    main = [f"decimal({name}({literal(x)}, {literal(y)})); put(10);" for name, x, y, _ in rows]
    (work / "native.nbl").write_text("use calls; fn main()->i64 {\n" + "\n".join(main) + "\nreturn 0;}")
    return unit, readback("".join(expected)), rows


def controls(raw, expected, library):
    for old, new, name, value in [
        ("@nabla_diff(%arg_x, %arg_y)", "@nabla_Diff(%arg_x, %arg_y)", "test2", -7),
        ("@nabla_take2(%v0, %v1)", "@nabla_take2(%v1, %v0)", "test2", 3),
        ("@nabla_take3(%v0, %v1, %v2)", "@nabla_take3(%v1, %v0, %v2)", "test3", -17),
    ]:
        edited = raw.replace(old, new, 1)
        require(readback(edited) != expected, f"missed verifying edit {new}")
        got = jit_module(edited, [("nabla_" + name, 2, 5)], library)
        require(got == f"{value}\n", f"unexpected result for {new}: {got}")
    print("Verified target and two operand edits. Equal-value swap preserved -17.")


def check(work):
    unit, expected, rows = generate(work)
    library = work / "report.so"
    run(os.environ.get("CC", "cc"), "-shared", "-fPIC", HERE / "report.c", "-o", library)
    run("bash", HERE / "first.sh", work)
    first = run("tools/emit-mlir", work / "mlir", unit)
    second = run("tools/emit-mlir", unit)
    require(first == second, "generations disagree")
    calls = [("nabla_" + name, x, y) for name, x, y, _ in rows]
    for generation, raw, native in [
        ("first", first, (work / "first.out").read_text()),
        ("second", second, run("./nabla", "run", work / "native.nbl")),
    ]:
        require(readback(raw) == expected, "raw positional call mismatch")
        check_rows("native", native, rows)
        check_rows("JIT", jit_module(raw, calls, library), rows)
        optimized = functions(run("mlir-opt", "--canonicalize", "--cse", data=raw))
        check_rows("optimized", jit_module(optimized, calls, library), rows)
        print(f"{generation}: raw readback and {len(rows)} native, raw and optimized results matched")
    controls(second, expected, library)


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        check(Path(directory))
