"""Optional differential replay of nested typed reductions. Run from repo root."""
from itertools import product
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from capture import Loop, capture, prepare_probe
from check import HERE, build, expect, run
from check_loop import literal, rows, signed
from check_statements import change
from statements import lower, translate

GRID = (HERE / "grid.nbl").read_text()
TRIANGLE = """fn triangle(seed: i64, n: i64) -> i64 {
    n = n * (n < comptime(4 + 9));
    var acc = seed;
    while (n > 0) {
        n = n - 2;
        let width = n - 1;
        var k = width * (width < 9);
        while (k > 1) {
            acc = acc * 3 + n * k;
            k = k - 2;
        }
        acc = acc + n;
    }
    return acc - seed;
}
"""
# Native observation order is specified independently of capture and lowering.
CASES = {
    "grid": (GRID, ("rows cols i total", "rows cols i total j prefix")),
    "triangle": (TRIANGLE, ("seed n acc", "seed n acc width k")),
}
SOURCE = (GRID + TRIANGLE).encode()
BOUNDS = [-2**63, -1, 0, 1, 2, 3, 5, 8, 11, 12, 13, 15, 16, 17, 2**63 - 1]
PAIRS = list(product(BOUNDS, repeat=2))
INPUT = "".join(f"{x} {y}\n" for x, y in PAIRS).encode()


def grid(x, y, edit=None):
    m = x if x < 17 else 0
    n = y if y < 17 else 0
    if edit == "unsigned" and n < 0:
        n = 0
    total = 0
    row = [1, 0, 0, x, y, m, total]
    for r, i in enumerate(range(m, 0, -1)):
        initial = total if edit == "reset" else 0
        row.extend([2, r, 0, x, y, i, total, n, initial])
        for c, j in enumerate(range(n, -1 if edit == "extra" else 0, -1)):
            # Closed form for the descending partial sum through column j.
            prefix = initial + i * (n + j) * (n - j + 1) // 2
            value = prefix - i * j if edit == "stale" else prefix
            total = signed(total + value * j)
            row.extend([2, r, c + 1, x, y, i, total, j - 1, signed(prefix)])
        total = signed(total + i * (initial + i * max(0, n) * (n + 1) // 2))
        row.extend([1, 0, r + 1, x, y, i - 1, total])
    return row + [total]


def triangle(seed, n):
    m = n if n < 13 else 0
    acc = seed
    row = [1, 0, 0, seed, m, acc]
    for r, i in enumerate(range(m - 2, -2, -2)):
        width = i - 1
        first = width if width < 9 else 0
        row.extend([2, r, 0, seed, i, acc, width, first])
        for c, j in enumerate(range(first, 1, -2)):
            acc = signed(3 * acc + i * j)
            row.extend([2, r, c + 1, seed, i, acc, width, j - 2])
        acc = signed(acc + i)
        row.extend([1, 0, r + 1, seed, i, acc])
    return row + [signed(acc - seed)]


def native():
    parts = []
    for name, (source, bindings) in CASES.items():
        parts.append(source)
        traced = source.replace(f"fn {name}", f"fn trace_{name}")
        first, outer, inner = traced.split("while (")
        traced = first
        for depth, (names, body) in enumerate(zip(bindings, (outer, inner), strict=True), 1):
            observe = f"see_{name}{depth}"
            params = ", ".join(f"{v}: i64" for v in names.split())
            parts.append(f"fn {observe}({params}) -> i64 {{ decimal({depth}); put(32);")
            parts.extend(f"decimal({v}); put(32);" for v in names.split())
            parts.append("return 0; }")
            args = ", ".join(names.split())
            traced += f"while ({observe}({args}) || {body}"
        parts.append(traced)
    parts.append("fn main() -> i64 {")
    for name in CASES:
        for x, y in PAIRS:
            call = f"{name}({literal(x)}, {literal(y)})"
            parts.append(f"decimal({call}); put(32); decimal(trace_{call}); put(10);")
    return "\n".join(parts + ["return 0; }"])


def observations(raw, sizes):
    # The native and CPU observers only write depth and source values.
    # Each taken outer step invokes the inner loop once, even on zero trips.
    result, *events, traced = raw
    expect("plain and observed returns", result, traced)
    row = []
    outer = -1
    pos = 0
    while pos < len(events):
        depth = events[pos]
        if depth == 1:
            outer += 1
            inner = 0
            row.extend([1, 0, outer])
        elif depth == 2 and outer >= 0:
            row.extend([2, outer, inner])
            inner += 1
        else:
            raise AssertionError("unexpected observation")
        end = pos + 1 + sizes[depth - 1]
        row.extend(events[pos + 1:end])
        pos = end
    expect("complete observations", pos, len(events))
    return row + [result]


def cpu(tmp, name, text, maps):
    # Keep the original function and add an instrumented copy of the same
    # candidate. Calls read block arguments without changing any transfers.
    traced = change(text, f"@{name}(", "@traced(")
    declarations = []
    driver = ['#include "bootstrap/runtime.h"', f"I {name}(I, I);", "I traced(I, I);"]
    for depth, (prefix, slots) in enumerate(zip(("", "inner_"), maps, strict=True), 1):
        types = ", ".join(["i64"] * len(slots))
        args = ", ".join(f"%{prefix}h{i}" for i in slots)
        header, = [line for line in text.splitlines() if line.startswith(f"^{prefix}header(")]
        declarations.append(f"func.func private @see{depth}({types})")
        call = f"  func.call @see{depth}({args}) : ({types}) -> ()"
        traced = change(traced, header, header + "\n" + call)
        params = ", ".join(f"I a{i}" for i in range(len(slots)))
        driver.append(f"void see{depth}({params}) {{ n_decimal({depth}); n_put(32);")
        driver.extend(f"n_decimal(a{i}); n_put(32);" for i in range(len(slots)))
        driver.append("}")
    driver.append(f"""I n_main(void) {{
    I x, y;
    while (scanf("%lld%lld", &x, &y) == 2) {{
        n_decimal({name}(x, y)); n_put(32);
        n_decimal(traced(x, y)); n_put(10);
    }}
    return 0;
}}""")
    module = tmp / "cpu.mlir"
    module.write_text(text + "\n".join(declarations) + "\n" + traced)
    path = tmp / "driver.c"
    path.write_text("\n".join(driver))
    exe = build(tmp, module, path)
    return rows(subprocess.run([exe], input=INPUT, stdout=subprocess.PIPE,
                               check=True, timeout=10).stdout)


def reject(probe):
    for old, new in [
        ("j = j - 1;", "j = j - 1; i = i - 1;"),
        ("j = j - 1;", "j = j - 1; j = 0;"),
        ("j = j - 1;", "j = i - 1;"),
        ("j = j - 1;", "j = j - 0;"),
        ("cols < 17", "cols < 18"),
        ("cols < 17", "rows < 17"),
        ("while (j", "j = cols; while (j"),
        ("while (j", "while (j > 0) { j = j - 1; } while (j"),
        ("let term = i", "while (0) {} let term = i"),
        ("let term = i", "let prefix = i"),
        ("let term = i", "return total; let term = i"),
        ("prefix * i", "term * i"),
        ("return total", "return j"),
    ]:
        try:
            translate(probe, (TRIANGLE + change(GRID, old, new)).encode())
        except ValueError:
            continue
        raise AssertionError(f"accepted {new}")


def replay(tmp, validator, fn, source, sizes):
    module = tmp / "candidate.mlir"
    name = fn.name
    identity = [list(range(size)) for size in sizes]

    def read(text, maps, diagnostic=None):
        module.write_text(text)
        run("mlir-opt", module)
        mapping = "/".join(",".join(map(str, slots)) for slots in maps)
        args = [validator, module, "--nested=" + mapping, name]
        if diagnostic:
            result = subprocess.run(args, input=b"1 0\n1 1\n", capture_output=True)
            expect("late rejection", (result.returncode, result.stdout), (2, b""))
            expect("diagnostic", diagnostic in result.stderr, True)
        else:
            return rows(run(*args, data=INPUT))

    def compare(text, maps, expected):
        expect("parsed MLIR", read(text, maps), expected)
        raw = cpu(tmp, name, text, maps)
        expect("CPU observations", [observations(r, sizes) for r in raw], expected)

    text = lower(fn)
    compare(text, identity, source)
    outer, inner = identity
    orders = [outer[1:] + outer[:1], inner[-2:] + inner[:-2]]
    inverse = [[order.index(i) for i in slots] for slots, order in zip(identity, orders)]
    rotated = lower(fn, *orders)
    compare(rotated, inverse, source)
    for depth in (0, 1):
        wrong = inverse.copy()
        wrong[depth] = identity[depth]
        expect("incorrect correspondence", read(rotated, wrong) != source, True)
    if name != "grid":
        return

    # Route the inner backedge through an equally wide non-header. Move
    # the outer header after the inner exit without changing any successors.
    forwarded = change(text, "br ^inner_header(%inner_h0", "br ^relay(%inner_h0")
    args = ", ".join(f"%p{i}: i64" for i in inner)
    values = ", ".join(f"%p{i}" for i in inner)
    types = ", ".join(["i64"] * len(inner))
    relay = f"^relay({args}):\n  cf.br ^inner_header({values} : {types})\n"
    a, b, c = map(forwarded.index, ("\n^header(", "\n^body:", "\n^done:"))
    moved = forwarded[:a] + forwarded[b:c] + forwarded[a:b] + "\n" + relay + forwarded[c:]
    compare(moved, identity, source)

    for edit, old, new, counts in [
        ("extra", "cmpi sgt, %inner_h4", "cmpi sge, %inner_h4", (130, 0)),
        ("unsigned", "cmpi slt, %h1", "cmpi ult, %h1", (20, 0)),
        ("reset", "%v18, %v19 :", "%v18, %h3 :", (90, 90)),
        ("stale", "muli %v30, %inner_h4", "muli %inner_h5, %inner_h4", (100, 100)),
    ]:
        expected = [grid(*pair, edit) for pair in PAIRS]
        compare(change(text, old, new), identity, expected)
        changed = sum(a != b for a, b in zip(expected, source, strict=True))
        results = sum(a[-1] != b[-1] for a, b in zip(expected, source, strict=True))
        print(f"{edit}: {changed} changed traces, {results} changed results")
        expect("changed traces and results", (changed, results), counts)

    stalled = change(text, "%v32, %v34, %v30", "%v32, %inner_h4, %v30")
    read(stalled, identity, b"path budget")
    read(text, [inner, outer], b"arity")
    read(text, [outer, inner[:-1] + [0]], b"permutation")
    read(text, [outer], b"outer/inner")
    # Two conditional branches alone do not establish two loops.
    acyclic = change(text, "br ^inner_header(%inner_h0, %inner_h1, %inner_h2, %v32, "
                     "%v34, %v30 : i64, i64, i64, i64, i64, i64)", "br ^inner_done")
    read(acyclic, identity, b"expected one inner loop")


def verify(tmp, validator, cli):
    expected = [oracle(*pair) for oracle in (grid, triangle) for pair in PAIRS]
    previous = None
    for gen in ("first", "second"):
        probe = tmp / f"{gen}.probe"
        raw = rows(run(tmp / f"{gen}.native"))
        expect("CLI vs native", raw, cli)
        sizes = {name: tuple(len(v.split()) for v in bindings)
                 for name, (_, bindings) in CASES.items()}
        native_rows = iter(raw)
        source = {name: [observations(next(native_rows), sizes[name]) for _ in PAIRS]
                  for name in CASES}
        expect("native count", len(raw), len(expected))
        expect("native vs oracle", source["grid"] + source["triangle"], expected)
        reject(probe)
        functions = capture(probe, SOURCE)
        emitted = translate(probe, SOURCE)
        run("mlir-opt", data=emitted)
        expect("functions", tuple(f.name for f in functions), tuple(CASES))
        if previous:
            expect("captures and MLIR", (functions, emitted), previous)
        previous = functions, emitted

        outer = functions[0].loop
        inner, = [s for s in outer.body if isinstance(s, Loop)]
        expect("loop identities", (outer.start, inner.start),
               (SOURCE.index(b"while (i"), SOURCE.index(b"while (j")))
        terms = [(inner.body, 0, b"term = i"), (outer.body, 3, b"term = prefix")]
        for block, index, declaration in terms:
            binding = SOURCE.index(declaration)
            expect("declaration", block[index].target, binding)
            expect("resolved use", block[index + 1].rhs.children[1].value, binding)
        for fn in functions:
            replay(tmp, validator, fn, source[fn.name], sizes[fn.name])
        print(f"{gen}: {len(expected)} nested traces and results matched native, oracle, "
              "readback and CPU, including independent permutations")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python3 -B check_nested.py PATH_TO_VALIDATOR")
    with TemporaryDirectory() as directory:
        tmp = Path(directory)
        prepare_probe(tmp)
        program = tmp / "native.nbl"
        program.write_text(native())
        run("bash", HERE.parent / "scalar-mlir/first.sh", tmp, "statements")
        late = TRIANGLE + GRID.replace("j = j - 1;", "j = j - 1; i = 0;")
        failed = subprocess.run([sys.executable, "-B", HERE / "statements.py"],
                                input=late.encode(), capture_output=True)
        expect("late CLI rejection", (failed.returncode, failed.stdout), (1, b""))
        expect("late CLI reason", b"inner write to outer counter" in failed.stderr, True)
        verify(tmp, Path(sys.argv[1]).resolve(), rows(run("./nabla", "run", program)))
