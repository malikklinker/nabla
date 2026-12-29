"""Compare ordered loop, arm and join observations on bounded reductions."""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from capture import Branch, Loop, Statement, capture, prepare_probe
from check import HERE, build, expect, run
from check_loop import literal, rows, signed
from check_nested import INPUT, PAIRS
from check_statements import change
from statements import lower, translate

MASKED = (HERE / "masked.nbl").read_text()
RAMP = """fn ramp(seed: i64, n: i64) -> i64 {
    n = n * (n < 17);
    var total = seed;
    while (n > 0) {
        let delta = 1 - n;
        if (delta) {
            total = total + seed * delta;
        } else {}
        total = total + delta * (n - 1);
        n = n - 1;
    }
    return total;
}
"""
SKIP = RAMP.replace("ramp", "skip").replace(" else {}", "")
# Independent source contracts: loop headers in nesting order, then join.
SITES = {
    "masked": ("rows cols i total", "rows cols i total j prefix",
               "rows cols i total j prefix weight"),
    "ramp": ("seed n total", "seed n total delta"),
    "skip": ("seed n total", "seed n total delta"),
}
SOURCE = (MASKED + RAMP + SKIP).encode()


def masked(x, y, stale=False):
    m = x if x < 17 else 0
    n = y if y < 17 else 0
    total = 0
    row = [1, x, y, m, total]
    for i in range(m, 0, -1):
        prefix = 0
        row.extend([2, x, y, i, total, n, prefix])
        for j in range(n, 0, -1):
            sign = 1 if j <= i else -1
            old = prefix
            prefix += i * (1 + sign * j)
            total += sign * (old if stale and sign == 1 else prefix)
            row.extend([3, int(j <= i), 4, x, y, i, total, j, prefix, i * j])
            total += i * j * prefix
            row.extend([2, x, y, i, total, j - 1, prefix])
        row.extend([1, x, y, i - 1, total])
    return row + [total]


def ramp(seed, n, edit=None):
    count = n if n < 17 else 0
    total = seed
    row = [1, seed, count, total]
    for i in range(count, 0, -1):
        k = i - 1
        taken = int(k > 0 or edit == "extra")
        total = signed(total - seed * k)
        delta = seed if not k and edit == "join" else -k
        row.extend([3, taken, 4, seed, i, total, delta])
        total = signed(total - k * k)
        row.extend([1, seed, k, total])
    return row + [total]


def native():
    # Observe entry to the executed arm. An absent else gets only the
    # observation, and the original uninstrumented function also runs.
    parts = [SOURCE.decode()]
    for name, source in zip(SITES, (MASKED, RAMP, SKIP), strict=True):
        traced = change(source, f"fn {name}", f"fn trace_{name}")
        *headers, join = SITES[name]
        chunks = traced.split("while (")
        traced = chunks[0]
        for depth, (names, body) in enumerate(zip(headers, chunks[1:], strict=True), 1):
            params = ", ".join(f"{v}: i64" for v in names.split())
            parts.append(f"fn see_{name}{depth}({params}) -> i64 {{ decimal({depth}); put(32);")
            parts.extend(f"decimal({v}); put(32);" for v in names.split())
            parts.append("return 0; }")
            args = ", ".join(names.split())
            traced += f"while (see_{name}{depth}({args}) || {body}"
        test = "if (j <= i) {" if name == "masked" else "if (delta) {"
        traced = change(traced, test, test + ' emit("3 1 ");')
        after = "let term = weight *" if name == "masked" else "total = total + delta"
        if name == "skip":
            traced = change(traced, after, "else {} " + after)
        traced = change(traced, "else {", 'else { emit("3 0 ");')
        report = 'emit("4 "); ' + "".join(f"decimal({v}); put(32);" for v in join.split())
        parts.append(change(traced, after, report + after))
    parts.append("fn main() -> i64 {")
    for name in SITES:
        for x, y in PAIRS:
            call = f"{name}({literal(x)}, {literal(y)})"
            parts.append(f"decimal({call}); put(32); decimal(trace_{call}); put(10);")
    return "\n".join(parts + ["return 0; }"])


def cpu(tmp, name, text, maps):
    # Instrument a second copy at actual destination blocks. The fixture
    # labels stay with their source arms even when edges are exchanged.
    traced = change(text, f"@{name}(", "@traced(")
    declarations = []
    driver = ['#include "bootstrap/runtime.h"', f"I {name}(I, I);", "I traced(I, I);"]
    sites = [("header", "h", "1", maps[0]), ("join", "j", "4", maps[-1]),
             ("yes", "", "3 1", []), ("no", "", "3 0", [])]
    if len(maps) == 3:
        sites.append(("inner_header", "inner_h", "2", maps[1]))
    for label, prefix, tag, slots in sites:
        types = ", ".join(["i64"] * len(slots))
        args = ", ".join(f"%{prefix}{i}" for i in slots)
        marker = f"^{label}" + ("(" if slots else ":")
        site, = [line for line in text.splitlines() if line.startswith(marker)]
        declarations.append(f"func.func private @see_{label}({types})")
        call = f"  func.call @see_{label}({args}) : ({types}) -> ()"
        traced = change(traced, site, site + "\n" + call)
        params = ", ".join(f"I a{i}" for i in range(len(slots))) or "void"
        driver.append(f'void see_{label}({params}) {{ n_emit("{tag} ");')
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
        ("let term = weight + i;", "let term = weight + i; j = 0;"),
        ("let term = weight - i;", "let term = weight - i; i = 0;"),
        ("let term = weight - i;", ""),  # no access to the sibling term
        ("let term = weight * prefix;", "term = weight * prefix;"),
        ("let term = weight - i;", "let term = weight - i; term = i;"),
        ("let term = weight - i;", "let term = weight - i; return i;"),
        ("let term = weight - i;", "let term = weight - i; if (i) {}"),
        ("if (j <= i)", "if (put(j))"),
        ("if (j <= i)", "if (j && i)"),
        ("} else {", "} else "),
        ("j = j - 1;", "if (j) {} j = j - 1;"),
        ("var j =", "if (i) {} var j ="),
    ]:
        try:
            translate(probe, (RAMP + change(MASKED, old, new)).encode())
        except ValueError:
            continue
        raise AssertionError(f"accepted {new}")


def verify_capture(functions):
    # Match the independently named observation order against declarations
    # in the native capture, including locals live only across the join.
    for fn in functions:
        live = list(fn.params)
        sites = []

        def visit(body):
            for item in body:
                if isinstance(item, Statement):
                    if item.kind != "set":
                        live.append(item.target)
                else:
                    sites.append(tuple(live))
                    if isinstance(item, Loop):
                        visit(item.body)
                    return

        visit((*fn.before, fn.loop))
        for offsets, names in zip(sites, SITES[fn.name], strict=True):
            for offset, name in zip(offsets, names.split(), strict=True):
                expect("live binding", SOURCE[offset:offset + len(name)], name.encode())

    grid, explicit, omitted = functions
    inner, = [s for s in grid.loop.body if isinstance(s, Loop)]
    branch, = [s for s in inner.body if isinstance(s, Branch)]
    expect("source if", branch.start, SOURCE.index(b"if (j"))
    for body, pattern in [(branch.yes, b"term = weight +"), (branch.no, b"term = weight -"),
                          (inner.body[2:], b"term = weight *")]:
        binding = SOURCE.index(pattern)
        expect("declaration and read", (body[0].target, body[1].rhs.children[1].value),
               (binding, binding))
    expect("empty and omitted", (explicit.loop.body[1].no, omitted.loop.body[1].no),
           ((), None))
    expect("same fallthrough", lower(explicit).replace("@ramp", "@skip"), lower(omitted))


def compare_rows(label, actual, expected):
    expect(label + " length", len(actual), len(expected))
    for i, (a, b) in enumerate(zip(actual, expected)):
        expect(f"{label} at {PAIRS[i % len(PAIRS)]}", a, b)


def replay(tmp, validator, fn, reference):
    module = tmp / "candidate.mlir"
    identity = [list(range(len(site.split()))) for site in SITES[fn.name]]

    def option(maps, polarity=1):
        return "--arms=" + "/".join(",".join(map(str, m)) for m in maps) + f"/{polarity}"

    def read(text, mapping, diagnostic=None, data=b"1 0\n1 1\n"):
        module.write_text(text)
        run("mlir-opt", module)
        args = [validator, module, mapping, fn.name]
        if diagnostic:
            result = subprocess.run(args, input=data, capture_output=True, timeout=10)
            expect("rejected without rows", (result.returncode, result.stdout), (2, b""))
            expect("diagnostic", diagnostic in result.stderr, True)
        else:
            return rows(run(*args, data=INPUT))

    def compare(text, maps, expected, polarity=1):
        compare_rows("readback", read(text, option(maps, polarity)), expected)
        compare_rows("CPU", cpu(tmp, fn.name, text, maps), [[r[-1], *r] for r in expected])

    text = lower(fn)
    compare(text, identity, reference)
    if fn.name == "skip":
        return

    def mutation(label, edited, oracle, counts):
        expected = [oracle(*pair) for pair in PAIRS]
        compare(edited, identity, expected)
        changed = sum(a != b for a, b in zip(expected, reference))
        results = sum(a[-1] != b[-1] for a, b in zip(expected, reference))
        print(f"{label}: {changed} changed traces, {results} changed results")
        expect(label, (changed, results), counts)

    if fn.name == "ramp":
        # At n=1 the contribution and post-join multiplier are both zero.
        mutation("extra arm", change(text, "cmpi ne, %v15", "cmpi sle, %v15"),
                 lambda x, y: ramp(x, y, "extra"), (150, 0))
        mutation("bad join", change(text, "%h2, %v15 :", "%h2, %h0 :"),
                 lambda x, y: ramp(x, y, "join"), (140, 0))
        read(text, "--nested=" + option(identity), b"outer/inner")
        read(text, option(identity), b"signed input pair", b"1 0\n1 ?\n")
        read(text, option(identity, 2), b"true-edge")
        read(text, option([identity[0], [0, 1, 1, 3]]), b"permutation")
        read(text, option([identity[0], [0, 1, 2]]), b"arity")
        read(change(text, "^yes, ^no", "^yes, ^yes"), option(identity), b"distinct arms")
        stalled = change(text, "%j0, %v31, %v29", "%j0, %j1, %v29")
        read(stalled, option(identity), b"path budget")
        return

    mutation("old prefix", change(text, "addi %inner_h3, %v37", "addi %inner_h3, %inner_h5"),
             lambda x, y: masked(x, y, True), (100, 100))
    # Permute all three sites. Invert the decision and exchange successors.
    # Forward one whole arm through another equally wide non-join block.
    orders = [slots[1:] + slots[:1] for slots in identity]
    inverse = [[order.index(i) for i in slots] for slots, order in zip(identity, orders)]
    equivalent = change(lower(fn, *orders), "cmpi ne, %v31", "cmpi eq, %v31")
    equivalent = change(equivalent, "^yes, ^no", "^no, ^yes")
    arm = equivalent.split("^yes:")[1].split("^no:")[0]
    equivalent = change(equivalent, arm, change(arm, "^join(", "^relay("))
    args = ", ".join(f"%p{i}: i64" for i in identity[-1])
    values = ", ".join(f"%p{i}" for i in identity[-1])
    types = ", ".join(["i64"] * len(identity[-1]))
    forwarded = f"^relay({args}):\n  cf.br ^join({values} : {types})\n"
    equivalent = change(equivalent, "^join(%j0:", forwarded + "^join(%j0:")
    compare(equivalent, inverse, reference, polarity=0)
    expect("wrong polarity", read(equivalent, option(inverse)) != reference, True)
    expect("stale join map", read(equivalent, option(inverse[:-1] + [identity[-1]], 0))
           != reference, True)


def verify(tmp, validator, cli):
    expected = {name: [oracle(*pair) for pair in PAIRS]
                for name, oracle in zip(SITES, (masked, ramp, ramp), strict=True)}
    compare_rows("native CLI", cli, [[r[-1], *r] for group in expected.values() for r in group])
    previous = None
    for gen in ("first", "second"):
        probe = tmp / f"{gen}.probe"
        raw = rows(run(tmp / f"{gen}.native"))
        compare_rows(gen + " native", raw, cli)
        reject(probe)
        functions = capture(probe, SOURCE)
        emitted = translate(probe, SOURCE)
        run("mlir-opt", data=emitted)
        expect("functions", tuple(f.name for f in functions), tuple(SITES))
        verify_capture(functions)
        if previous:
            expect("captures and MLIR", (functions, emitted), previous)
        previous = functions, emitted
        for fn in functions:
            replay(tmp, validator, fn, expected[fn.name])
        print(f"{gen}: {len(raw)} traces and results matched native, reference, readback and CPU")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python3 -B check_arms.py PATH_TO_VALIDATOR")
    with TemporaryDirectory() as directory:
        tmp = Path(directory)
        prepare_probe(tmp)
        program = tmp / "native.nbl"
        program.write_text(native())
        run("bash", HERE.parent / "scalar-mlir/first.sh", tmp, "statements")
        late = RAMP + change(MASKED, "prefix - term;", "prefix - term; i = 0;")
        failed = subprocess.run([sys.executable, "-B", HERE / "statements.py"],
                                input=late.encode(), capture_output=True)
        expect("late CLI rejection", (failed.returncode, failed.stdout), (1, b""))
        expect("late CLI reason", b"inner write to outer counter" in failed.stderr, True)
        verify(tmp, Path(sys.argv[1]).resolve(), rows(run("./nabla", "run", program)))
