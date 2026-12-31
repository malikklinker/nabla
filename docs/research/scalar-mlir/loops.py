"""Finite source, state and stock CPU checks for the optional while lowering."""
from itertools import product
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from check import HERE, check_rows, jit_module, readback, run, wrap
from corpus import literal, values

WALK = """fn walk(x: i64, y: i64, n: i64) -> i64 {
    let saved = x;
    x = x + y;
    while (n > 0) {
        x = x + n;
        y = y + x * n;
        n = n - 1;
    }
    return x - y + saved;
}
"""
INPUTS = list(product(values, [0, 1, -1], [-1, 0, 1, 2, 5]))


def walk(x, y, n):
    saved = x
    x = wrap(x + y)
    yield from (x, y, n)
    for i in range(n, 0, -1):
        x = wrap(x + i)
        y = wrap(y + i * x)
        yield from (x, y, i - 1)
    yield wrap(x - y + saved)


def nested(name, width, step):
    # The inner counter is fresh each trip. Its spelling is reused at exit.
    return f"""fn {name}(x: i64, n: i64, stop: i64) -> i64 {{
    var a = x;
    while (n > 0) {{
        let saved = a;
        var j = {width};
        while (j) {{
            if (a < 0) {{
                if (stop == n) {{ return a - saved + j; }}
                a = j - a;
            }} else {{ a = a * 3 + j; }}
            j = j - 1;
        }}
        x = a - saved + x * n;
        n = n - {step};
    }}
    let j = a - x;
    return j + n;
}}
"""


def evaluate(x, n, stop, width, step):
    a = x
    for i in range(n, 0, -step):
        saved = a
        for j in range(width, 0, -1):
            if a < 0 and i == stop:
                return wrap(a - saved + j)
            a = wrap(j - a if a < 0 else 3 * a + j)
        x = wrap(a - saved + x * i)
        n = i - step
    return wrap(a - x + n)


def observe(function, args, library):
    # Probe a copy of the emitted function, after uninstrumented readback.
    header = "^loop2(%v1: i64, %v2: i64, %v3: i64):"
    if function.count(header) != 1:
        raise SystemExit("expected one walk header")
    calls = "".join(f"\n  func.call @report(%v{i}) : (i64) -> ()" for i in (1, 2, 3))
    traced = function.replace(header, header + calls)
    output = jit_module(traced, [("nabla_walk", *a) for a in args], library)
    return list(map(int, output.splitlines()))


def controls(function, expected, library):
    # At (2, 0, 1) x + y equals x, and both updates produce 3. A stale
    # initial value and two swaps preserve this trace despite distinct uses.
    cases = [
        ("%v0, %arg_y,", "%arg_x, %arg_y,", [2, 0, 1, 3, 3, 0, 2]),
        ("%v0, %arg_y,", "%arg_y, %v0,", [0, 2, 1, 1, 3, 0, 0]),
        ("%v6, %v8,", "%v1, %v8,", [2, 0, 1, 2, 3, 0, 1]),
        ("%v6, %v8,", "%v8, %v6,", [2, 0, 1, 3, 3, 0, 2]),
        ("subi %v1, %v2", "subi %arg_x, %v2", [2, 0, 1, 3, 3, 0, 1]),
        ("subi %v1, %v2", "subi %v2, %v1", [2, 0, 1, 3, 3, 0, 2]),
        ("cmpi sgt,", "cmpi sge,", [2, 0, 1, 3, 3, 0, 3, 3, -1, 2]),
        # A stale counter or test may not terminate. Only parse and verify.
        ("%v6, %v8, %v10", "%v6, %v8, %v3", None),
        ("cmpi sgt, %v3,", "cmpi sgt, %arg_n,", None),
    ]
    for old, new, trace in cases:
        if function.count(old) != 1:
            raise SystemExit(f"missing unique control site {old}")
        edited = function.replace(old, new)
        if readback(edited) == expected:
            raise SystemExit(f"missed {new}")
        if trace is not None and observe(edited, [(2, 0, 1)], library) != trace:
            raise SystemExit(f"unexpected trace for {new}")
    # A definition from the body is unavailable along the zero-trip path.
    bad = function.replace("subi %v1, %v2", "subi %v6, %v2")
    rejected = subprocess.run(["mlir-opt"], input=bad, text=True, capture_output=True)
    if not rejected.returncode or "does not dominate" not in rejected.stderr:
        raise SystemExit("expected dominance rejection at the loop exit")
    print(f"Detected {len(cases)} verifying edits and one non-dominating exit operand")


def check(work):
    rows = [("walk", *args, list(walk(*args))[-1]) for args in INPUTS]
    source = work / "loops.nbl"
    program = WALK
    for width, step in product([0, 1, 3], [1, 2]):
        name = f"nested{width}_{step}"
        program += nested(name, width, step)
        for args in product(values, [0, 1, 2, 5], [0, 1, 3]):
            rows.append((name, *args, evaluate(*args, width, step)))
    source.write_text(program)
    (work / "corpus.nbl").write_text("fn id(x: i64) -> i64 := x;")
    native = work / "native.nbl"
    body = [f"decimal({name}({', '.join(map(literal, args))})); put(10);" for name, *args, _ in rows]
    native.write_text("use loops;\nfn main() -> i64 {\n" + "\n".join(body) + "\nreturn 0; }")
    library = work / "report.so"
    run(os.environ.get("CC", "cc"), "-shared", "-fPIC", HERE / "report.c", "-o", library)
    run("bash", HERE / "first.sh", work)
    first = run("tools/emit-mlir", work / "mlir", source)
    second = run("tools/emit-mlir", source)
    if first != second:
        raise SystemExit("loop output differs across generations")
    expected = readback((HERE / "loops.mlir").read_text())
    calls = [("nabla_" + name, *args) for name, *args, _ in rows]
    for generation, functions, output in [
        ("first", first, (work / "first.out").read_text()),
        ("second", second, run("./nabla", "run", native)),
    ]:
        function = functions.split("}\n", 1)[0] + "}\n"
        if readback(function) != expected:
            raise SystemExit(f"{generation}: walk readback mismatch")
        check_rows("native", output, rows)
        check_rows("JIT", jit_module(functions, calls, library), rows)
        if observe(function, INPUTS, library) != [v for args in INPUTS for v in walk(*args)]:
            raise SystemExit(f"{generation}: walk trace mismatch")
        print(f"{generation}: walk readback, {len(INPUTS)} traces and {len(rows)} signed results matched")
    controls(function, expected, library)


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        check(Path(directory))
