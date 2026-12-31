"""Run from the root under timeout. Even a finite skipped call can be expensive."""
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from calls import reference
from check import HERE, check_rows, jit_module, readback, run, wrap
from corpus import literal, pairs
from sites import functions, report, require


# The two names resolve to different declarations with the same signature.
HELPERS = {"diff": (11, "x - y"), "Diff": (12, "x + y")}
WALK = """fn walk(x:i64, y:i64)->i64 {
    let saved = x && diff(x,y);
    var a = y || Diff(y,x);
    var n = 3;
    while (n && diff(x,n)) {
        if (a || Diff(y,n)) {
            let t = y && diff(a,x);
            a = diff(a,t) || diff(x,n);
        } else {
            let t = x || Diff(a,y);
            a = diff(t,y);
        }
        n = n - 1;
    }
    return x + diff(saved,a) + (n && Diff(x,y));
}
"""


def oracle(name, x, y, events):
    # Independent formulas. Python and/or select operands, so normalize
    # explicitly before every arithmetic use or argument transfer.
    def sub(a, b):
        events.extend((11, a, b))
        return wrap(a - b)

    def add(a, b):
        events.extend((12, a, b))
        return wrap(a + b)

    def gate(a, b):
        return int(bool(a and sub(a, b)))

    if name == "gate":
        return gate(x, y)
    if name == "either":
        return int(bool(x or add(y, x)))
    if name == "args":
        return sub(int(bool(x and (y or sub(x, y)))), int(bool(y or (x and add(y, x)))))
    if name == "chain":
        return int(bool(sub(x, y) and add(y, x) and gate(y, x) or sub(y, x) or add(x, y)))
    if name == "skip":
        return 1
    require(name == "walk", name)
    saved, a, n = gate(x, y), int(bool(y or add(y, x))), 3
    while n and sub(x, n):
        if a or add(y, n):
            t = int(bool(y and sub(a, x)))
            a = int(bool(sub(a, t) or sub(x, n)))
        else:
            t = int(bool(x or add(a, y)))
            a = sub(t, y)
        n -= 1
    return wrap(x + sub(saved, a) + int(bool(n and add(x, y))))


def generate(work):
    helpers, traced = [], []
    for name, (tag, expr) in HELPERS.items():
        helpers.append(f"fn {name}(x:i64,y:i64)->i64 := {expr};")
        traced.append(f"fn trace_{name}(x:i64,y:i64)->i64 {{ decimal({tag}); put(10); "
                      f"decimal(x); put(10); decimal(y); put(10); return {expr}; }}")
    (work / "corpus.nbl").write_text("\n".join(helpers))
    # Expanding the skipped body would reach 2**36 calls to diff.
    cost = ["fn cost0(x:i64)->i64 := diff(x,1);"]
    for i in range(36):
        cost.append(f"fn cost{i+1}(x:i64)->i64 := cost{i}(x) + cost{i}(x);")
    expressions = {
        "gate": "x && diff(x,y)",
        "either": "x || Diff(y,x)",
        "args": "diff(x && (y || diff(x,y)), y || (x && Diff(y,x)))",
        "chain": "diff(x,y) && Diff(y,x) && gate(y,x) || diff(y,x) || Diff(x,y)",
        "skip": "(0 && cost36(x)) + (1 || cost36(y))",
    }
    bodies = [f"fn {k}(x:i64,y:i64)->i64 := {v};" for k, v in expressions.items()]
    source = "\n".join([*bodies[:3], *cost, *bodies[3:], WALK])
    unit = work / "lazy.nbl"
    unit.write_text("use corpus;\n" + source)
    # Separate native copies. Only the two leaf helpers perform IO.
    traced.append(re.sub(r"\b(\w+)\(", r"trace_\1(", source))
    rows, trace = [], []
    for name in [*expressions, "walk"]:
        for x, y in pairs:
            value = oracle(name, x, y, trace)
            rows.append((name, x, y, value))
            trace.append(value)
    main = [f"decimal({prefix}{name}({literal(x)}, {literal(y)})); put(10);"
            for prefix in ("", "trace_") for name, x, y, _ in rows]
    (work / "native.nbl").write_text("use lazy;\n" + "\n".join(traced + [
        "fn main()->i64 {", *main, "return 0; }"]))
    return unit, rows, trace


def instrument(raw):
    for name, (tag, _) in HELPERS.items():
        header = f"func.func @nabla_{name}(%arg_x: i64, %arg_y: i64) -> i64 {{"
        require(raw.count(header) == 1, name)
        raw = raw.replace(header, header + "\n" + report(tag, ["%arg_x", "%arg_y"]))
    return raw


def correspondence(raw):
    # Independently specify both branch polarities, edge operands, targets,
    # ordered argument positions and return uses. Generic printing drops names.
    expected = [reference("diff", "xy", ["%s = arith.subi %x, %y : i64"], "s"),
                reference("Diff", "xy", ["%s = arith.addi %x, %y : i64"], "s")]

    def branch(key, left, op, body, result):
        take, skip = f"^take{key}", f"^end{key}(%p{key} : i1)"
        edges = (take, skip) if op == "&&" else (skip, take)
        return [f"%p{key} = arith.cmpi ne, %{left}, %z : i64",
                f"cf.cond_br %p{key}, {edges[0]}, {edges[1]}", f"{take}:", *body,
                f"%q{key} = arith.cmpi ne, %{result}, %z : i64",
                f"cf.br ^end{key}(%q{key} : i1)", f"^end{key}(%b{key}: i1):",
                f"%r{key} = arith.extui %b{key} : i1 to i64"]

    sub = ["%sub = func.call @nabla_diff(%x, %y) : (i64, i64) -> i64"]
    add = ["%add = func.call @nabla_Diff(%y, %x) : (i64, i64) -> i64"]
    expected.append(reference("gate", "xy", branch("a", "x", "&&", sub, "sub"), "ra"))
    expected.append(reference("either", "xy", branch("b", "x", "||", add, "add"), "rb"))
    left = branch("a", "x", "&&", branch("b", "y", "||", sub, "sub"), "rb")
    right = branch("c", "y", "||", branch("d", "x", "&&", add, "add"), "rd")
    expected.append(reference("args", "xy", [*left, *right,
        "%out = func.call @nabla_diff(%ra, %rc) : (i64, i64) -> i64"], "out"))
    prefix = raw.split("func.func @nabla_cost0(")[0]
    require(readback(prefix) == readback("".join(expected)), "guard correspondence")
    return prefix


def controls(raw, library):
    expected = readback(raw)
    # At (2, 0) the same result survives every edit, even a skipped call.
    call = [("nabla_gate", 2, 0)]
    for old, new, events in [
        ("^rhs0, ^logic0(%l0 : i1)", "^logic0(%l0 : i1), ^rhs0", [1]),
        ("call @nabla_diff", "call @nabla_Diff", [12, 2, 0, 1]),
        ("diff(%arg_x, %arg_y)", "diff(%arg_y, %arg_x)", [11, 0, 2, 1]),
        ("^logic0(%r0 : i1)", "^logic0(%l0 : i1)", [11, 2, 0, 1]),
    ]:
        edited = raw.replace(old, new, 1)
        require(readback(edited) != expected, f"missed {new}")
        require(jit_module(edited, call, library) == "1\n", new)
        got = jit_module(instrument(edited), call, library)
        require(list(map(int, got.splitlines())) == events, new)
    # Both ordered arguments are one. Even the complete helper traces
    # cannot distinguish this swap of distinct nested join identities.
    edited = raw.replace("diff(%v0, %v3)", "diff(%v3, %v0)")
    require(readback(edited) != expected, "missed equal join swap")
    call = [("nabla_args", 2, 0)]
    require(jit_module(edited, call, library) == "0\n", "join swap")
    require(jit_module(instrument(edited), call, library) ==
            jit_module(instrument(raw), call, library), "unexpected trace difference")
    bad = raw.replace("func.return %v0 : i64\n}\nfunc.func @nabla_either",
                      "func.return %v1 : i64\n}\nfunc.func @nabla_either")
    failed = subprocess.run(["mlir-opt"], input=bad, text=True, capture_output=True)
    require(failed.returncode and "does not dominate" in failed.stderr, "non-dominating RHS")
    print("Detected five verifying equal-result edits and one dominance violation")


def check(work):
    unit, rows, trace = generate(work)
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
        prefix = correspondence(raw)
        lines = native.splitlines(keepends=True)
        check_rows("native", "".join(lines[:len(rows)]), rows)
        require(list(map(int, lines[len(rows):])) == trace, "native trace")
        check_rows("JIT", jit_module(raw, calls, library), rows)
        optimized = functions(run("mlir-opt", "--canonicalize", "--cse", data=raw))
        check_rows("optimized", jit_module(optimized, calls, library), rows)
        observed = jit_module(instrument(raw), calls, library)
        require(list(map(int, observed.splitlines())) == trace, "MLIR trace")
        print(f"{generation}: {len(rows)} results, {(len(trace)-len(rows))//3} helper entries matched")
    controls(prefix, library)


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        check(Path(directory))
