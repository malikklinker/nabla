"""Checked block callees across imports, lexical scopes, joins and lazy edges."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from calls import reference
from check import HERE, check_rows, jit_module, readback, run, wrap
from corpus import literal, pairs
from sites import functions, report, require


def generate(work):
    (work / "corpus.nbl").write_text("fn sub(x:i64,y:i64)->i64 := x-y;")
    (work / "helpers.nbl").write_text("""use corpus;
fn diff(x:i64,y:i64)->i64 { let put = sub(x,y); return put; }
fn Diff(x:i64,y:i64)->i64 { let put = x + y; return put; }
fn pick(x:i64,y:i64)->i64 {
    let saved = diff(x,y);
    if (x) {
        let put = sub(y,x);
        if (put) { return diff(saved,put); }
    } else {
        let put = Diff(y,x);
        return put;
    }
    let put = diff(x,saved);
    return put;
}
""")
    unit = work / "blocks.nbl"
    unit.write_text("""use helpers;
fn gate(x:i64,y:i64)->i64 := x && pick(y,x);
fn equal(x:i64,y:i64)->i64 := diff(sub(x,y),sub(x,y));
""")

    def pick(x, y):
        if not x:
            return y
        if y != x:
            return wrap(2 * (x - y))
        return x

    rows, trace = [], []
    for x, y in pairs:
        rows.append(("pick", x, y, pick(x, y)))
        value = int(bool(x and pick(y, x)))
        rows.append(("gate", x, y, value))
        if x:
            trace.extend((17, y, x))
        trace.append(value)
        rows.append(("equal", x, y, 0))
    main = [f"decimal({name}({literal(x)}, {literal(y)})); put(10);" for name, x, y, _ in rows]
    (work / "native.nbl").write_text("use blocks; fn main()->i64 {\n" + "\n".join(main) + "\nreturn 0;}")
    return unit, rows, trace


def expected_module():
    def call(result, name, a, b):
        return f"%{result} = func.call @nabla_{name}(%{a}, %{b}) : (i64, i64) -> i64"

    return readback("".join([
        reference("sub", "xy", ["%s = arith.subi %x, %y : i64"], "s"),
        reference("diff", "xy", [call("d", "sub", "x", "y")], "d"),
        reference("Diff", "xy", ["%s = arith.addi %x, %y : i64"], "s"),
        reference("pick", "xy", [
            call("saved", "diff", "x", "y"),
            "%p = arith.cmpi ne, %x, %z : i64", "cf.cond_br %p, ^left, ^right",
            "^left:", call("a", "sub", "y", "x"),
            "%q = arith.cmpi ne, %a, %z : i64", "cf.cond_br %q, ^early, ^next",
            "^early:", call("b", "diff", "saved", "a"), "func.return %b : i64",
            "^next:", "cf.br ^inner(%x, %y : i64, i64)",
            "^inner(%i: i64, %j: i64):", "cf.br ^outer(%i, %j : i64, i64)",
            "^right:", call("c", "Diff", "y", "x"), "func.return %c : i64",
            "^outer(%u: i64, %v: i64):", call("d", "diff", "u", "saved")], "d"),
        reference("gate", "xy", [
            "%p = arith.cmpi ne, %x, %z : i64", "cf.cond_br %p, ^take, ^end(%p : i1)",
            "^take:", call("v", "pick", "y", "x"), "%q = arith.cmpi ne, %v, %z : i64",
            "cf.br ^end(%q : i1)", "^end(%bit: i1):", "%r = arith.extui %bit : i1 to i64"], "r"),
        reference("equal", "xy", [call("a", "sub", "x", "y"), call("b", "sub", "x", "y"),
                                  call("d", "diff", "a", "b")], "d"),
    ]))


def controls(raw, expected, library):
    # Wrong target and reversed arguments change pick(2,1) from 2 to 4 and 0.
    site = "diff(%arg_x, %arg_y)"
    # At (2,0) the target edit is invisible. At (2,2) the order edit is.
    for replacement, value, same_y, same_value in [
        ("Diff(%arg_x, %arg_y)", 4, 0, 4), ("diff(%arg_y, %arg_x)", 0, 2, 2),
    ]:
        edited = raw.replace(site, replacement, 1)
        require(readback(edited) != expected, replacement)
        calls = [("nabla_pick", 2, 1), ("nabla_pick", 2, same_y)]
        require(jit_module(raw, calls, library) == f"2\n{same_value}\n", "original")
        require(jit_module(edited, calls, library) == f"{value}\n{same_value}\n", replacement)
    # Only edit equal. The two sub results are distinct definitions but
    # always equal, even when the subtraction wraps.
    before, header, body = raw.partition("func.func @nabla_equal(")
    edited = before + header + body.replace("diff(%v0, %v1)", "diff(%v1, %v0)")
    require(readback(edited) != expected, "missed equal operand swap")
    require(jit_module(edited, [("nabla_equal", 2, 1)], library) == "0\n", "equal swap")
    print("Detected three verifying edits, including the equal operand swap")


def check(work):
    unit, rows, trace = generate(work)
    library = work / "report.so"
    run(os.environ.get("CC", "cc"), "-shared", "-fPIC", HERE / "report.c", "-o", library)
    run("bash", HERE / "first.sh", work)
    first = run("tools/emit-mlir", work / "mlir", unit)
    second = run("tools/emit-mlir", unit)
    require(first == second, "generations disagree")
    expected = expected_module()
    calls = [("nabla_" + name, x, y) for name, x, y, _ in rows]
    for generation, raw, native in [
        ("first", first, (work / "first.out").read_text()),
        ("second", second, run("./nabla", "run", work / "native.nbl")),
    ]:
        require(readback(raw) == expected, "block call correspondence")
        check_rows("native", native, rows)
        check_rows("JIT", jit_module(raw, calls, library), rows)
        optimized = functions(run("mlir-opt", "--canonicalize", "--cse", data=raw))
        check_rows("optimized", jit_module(optimized, calls, library), rows)
        header = "func.func @nabla_pick(%arg_x: i64, %arg_y: i64) -> i64 {"
        observed = raw.replace(header, header + "\n" + report(17, ["%arg_x", "%arg_y"]))
        gates = [call for call in calls if call[0] == "nabla_gate"]
        got = jit_module(observed, gates, library)
        require(list(map(int, got.splitlines())) == trace, "selected and skipped block calls")
        print(f"{generation}: readback, {len(rows)} results and {len(gates)} gate traces matched")
    controls(second, expected, library)


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        check(Path(directory))
