"""Optional typed statements, mapped readback and CPU regression checks."""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from capture import capture, prepare_probe
from check import HERE, ROOT, build, expect, run
from check_loop import INPUT, PAIRS, literal, rows, signed
from statements import lower, translate

SCAN = (HERE / "scan.nbl").read_text()
SWEEP = """fn sweep(left: i64, fuel: i64) -> i64 {
    var score = left - 1;
    var last = 2;
    fuel = fuel * (fuel < 17);
    while (fuel > 0) {
        fuel = fuel - 1;
        score = score + left * (fuel + 1);
        last = last + score * (fuel + 1);
        left = left + fuel + 1;
    }
    return last + left;
}
"""
MIX = """fn mix(start: i64, steps: i64) -> i64 {
    let bias = 3;
    var ticks = steps * (steps < comptime(4 + 5));
    var out = start;
    while (ticks > 1) {
        let delta = ticks - bias;
        out = out * delta;
        out = out + ticks;
        ticks = ticks - 2;
    }
    let delta = out - ticks;
    return delta;
}
"""
# Independent native probes specify source bindings in lexical order.
CASES = {
    "scan": (SCAN, "acc n total"),
    "sweep": (SWEEP, "left fuel score last"),
    "mix": (MIX, "start steps bias ticks out"),
}
SOURCE = "".join(source for source, _ in CASES.values()).encode()


def reference(name, x, y, control=None):
    count = y if y < (9 if name == "mix" else 17) else 0
    if name == "mix":
        out = x
        row = [x, y, 3, count, out]
        for i in range(count, 1, -2):
            out = signed(out * (i - 3) + i)
            count = i - 2
            row.extend([x, y, 3, count, out])
        return row + [signed(out - count)]
    if name == "sweep":
        score, last = signed(x - 1), 2
        row = [x, count, score, last]
        for i in range(count, -1 if control == "extra" else 0, -1):
            score = signed(score + x * i)
            last = signed(last + score * i)
            x = signed(x + i)
            row.extend([x, i - 1, score, last])
        return row + [signed(last + x)]
    total = 0
    row = [x, count, total]
    for i in range(count, 0, -1):
        total = signed(total + x + (0 if control == "stale" else i))
        x = signed(x + i)
        row.extend([x, i - 1, total])
    return row + [total]


def native():
    parts = []
    for name, (source, bindings) in CASES.items():
        names = bindings.split()
        args = ", ".join(names)
        params = ", ".join(f"{v}: i64" for v in names)
        parts += [source, f"fn see_{name}({params}) -> i64 {{"]
        parts += [f"decimal({v}); put(32);" for v in names]
        parts += ["return 0; }", source.replace(f"fn {name}", f"fn trace_{name}")
                  .replace("while (", f"while (see_{name}({args}) || ")]
    parts.append("fn main() -> i64 {")
    for name in CASES:
        for x, y in PAIRS:
            call = f"{name}({literal(x)}, {literal(y)})"
            parts.append(f"decimal({call}); put(32); decimal(trace_{call}); put(10);")
    return "\n".join(parts + ["return 0; }"])


def reject(probe):
    for old, new in [
        ("var total", "let total"), ("var total", "var acc"),
        ("var total = 0", "var total = total"), ("total + acc", "total + bad"),
        ("total + acc", "total + put(65)"), ("total + acc", "total && put(65)"),
        ("return total;", "defer step(); return total;"),
        ("return total;", "step(); return total;"),
        ("return total;", "return total; acc = 1;"),
        ("return total;", "var unused = 0; return total;"),
        ("return total;", "if (acc) { return acc; } return total;"),
        ("n < 17", "acc < 17"), ("n < 17", "n < 18"), ("n > 0", "n >= 0"),
        ("n - 1", "n - 0"), ("n - 1", "acc - 1"), ("n - 1;", "n - 1; n = 3;"),
        ("while (", "n = acc; while ("), ("while (", "while (0) {} while ("),
        ("acc = acc", "return acc; acc = acc"), ("n: i64", "n: Bad"),
    ]:
        bad = SCAN.replace(old, new)
        if bad == SCAN:
            raise AssertionError(old)
        # Even a valid previous function must not reach the caller.
        try:
            translate(probe, (MIX + bad).encode())
        except ValueError:
            continue
        raise AssertionError(f"accepted {new}")


def change(text, old, new):
    expect("unique edit", text.count(old), 1)
    return text.replace(old, new)


def check(tmp, validator):
    prepare_probe(tmp)
    program = tmp / "native.nbl"
    program.write_text(native())
    run("bash", HERE.parent / "scalar-mlir/first.sh", tmp, "statements")
    cli = rows(run("./nabla", "run", program))
    expected = [reference(name, *pair) for name in CASES for pair in PAIRS]
    expect("CLI native and observed", cli, [[r[-1], *r] for r in expected])
    public = [sys.executable, "-B", HERE / "statements.py"]
    late = MIX + SCAN.replace("return total;", "return total + put(65);")
    failed = subprocess.run(public, input=late.encode(), capture_output=True)
    expect("late CLI rejection", (failed.returncode, failed.stdout), (1, b""))
    expect("late CLI reason", b"unsupported expression" in failed.stderr, True)
    expect("scan witness", reference("scan", 1, 1)[-1], 2)
    expect("stale witness", reference("scan", 1, 1, "stale")[-1], 1)

    module = tmp / "program.mlir"
    driver = tmp / "driver.c"

    def replay(text, name, slots, obligations, control=None):
        module.write_text(text)
        mapping = "--header=" + ",".join(map(str, slots))
        actual = rows(run(validator, module, mapping, name, data=INPUT))
        if control:
            edited = [reference(name, *pair, control) for pair in PAIRS]
            changes = sum(a != b for a, b in zip(edited, obligations, strict=True))
            expect("changed traces", changes, 128 if control == "stale" else 152)
            changed_results = sum(a[-1] != b[-1] for a, b in zip(edited, obligations, strict=True))
            expect("changed results", changed_results, 128 if control == "stale" else 0)
            obligations = edited
        expect("mapped state and result", actual, obligations)
        driver.write_text(f"""#include "bootstrap/runtime.h"
I {name}(I, I);
I n_main(void) {{
    I x, y;
    while (scanf("%lld%lld", &x, &y) == 2) {{
        n_decimal({name}(x, y));
        n_put(10);
    }}
    return 0;
}}
""")
        exe = build(tmp, module, driver)
        expect("CPU", rows(run(exe, data=INPUT)), [[r[-1]] for r in obligations])

    def decline(text, mapping, diagnostic, data=b"1 1\n"):
        module.write_text(text)
        run("mlir-opt", module)
        result = subprocess.run([validator, module, "--header=" + mapping, "scan"],
                                input=data, capture_output=True)
        expect("rejection", (result.returncode, result.stdout), (2, b""))
        expect("diagnostic", diagnostic in result.stderr, True)

    previous = None
    for gen in ("first", "second"):
        probe = tmp / f"{gen}.probe"
        raw = rows(run(tmp / f"{gen}.native"))
        expect("native generations vs CLI", raw, cli)
        # Freeze native observations before emitting any candidate.
        obligations = iter(row[1:] for row in raw)
        functions = capture(probe, SOURCE)
        expect("lexical order", tuple(f.name for f in functions), tuple(CASES))
        scan, sweep, mix = functions
        expect("resolved dependency", scan.loop.body[1].rhs.children[1].value, scan.params[0])
        expect("while offset", scan.loop.start, SOURCE.index(b"while"))
        expect("return offset", scan.return_start, SOURCE.index(b"return"))
        expect("statement offset", scan.loop.body[1].start, SOURCE.index(b"total = total"))
        inner, outer = mix.loop.body[0].target, mix.after[0].target
        expect("separate declarations", inner != outer, True)
        expect("inner read", mix.loop.body[1].rhs.children[1].value, inner)
        expect("outer read", mix.result.value, outer)
        emitted = translate(probe, SOURCE)
        run("mlir-opt", data=emitted)
        if previous is not None:
            expect("captures and MLIR across generations", (functions, emitted), previous)
        previous = functions, emitted
        reject(probe)
        expect("fresh capture", capture(probe, SCAN.encode()), (scan,))
        for fn in functions:
            name = fn.name
            source = [next(obligations) for _ in PAIRS]
            slots = list(range(len(CASES[name][1].split())))
            text = lower(fn)
            replay(emitted.decode(), name, slots, source)
            order = slots[1:] + slots[:1]
            replay(lower(fn, order), name, [order.index(i) for i in slots], source)
            if fn == scan:
                # This is a legal permutation, but the wrong correspondence.
                wrong = rows(run(validator, module, "--header=0,1,2", name, data=b"1 1\n"))
                expect("wrong mapping witness", wrong, [[1, 0, 1, 0, 2, 2, 2]])
                forward = change(text, "^header(%h0:", """^header(%p: i64, %q: i64, %r: i64):
  cf.br ^test(%p, %q, %r : i64, i64, i64)
^test(%h0:""")
                replay(forward, name, slots, source)
                replay(run("mlir-opt", "--canonicalize", data=forward.encode()).decode(),
                       name, slots, source)
                stale = change(text, "addi %h2, %v15", "addi %h2, %h0")
                replay(stale, name, slots, source, "stale")
                stalled = change(text, "br ^header(%v15, %v18", "br ^header(%v15, %h1")
                decline(stalled, "0,1,2", b"path budget", b"1 0\n1 1\n")
                recursive = change(text, "^body:", """^body:
  %unused = func.call @scan(%a, %v5) : (i64, i64) -> i64""")
                decline(recursive, "0,1,2", b"recursive loop entry")
                ambiguous = change(text, "^body:", """^body:
  cf.cond_br %v12, ^work, ^done
^work:""")
                decline(ambiguous, "0,1,2", b"ambiguous loop header")
                decline(text, "0,1,1", b"permutation")
                decline(text, "0,1", b"arity")
                decline(text, "0,1,2", b"signed input", b"1 1\n1 X\n")
            if fn == sweep:
                extra = change(text, "cmpi sgt,", "cmpi sge,")
                replay(extra, name, slots, source, "extra")
        print(f"{gen}: {len(expected)} source traces, permuted headers, forwarding, "
              "CPU, stale/extra/stalled and rejection checks passed")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python3 -B check_statements.py PATH_TO_VALIDATOR")
    with TemporaryDirectory() as directory:
        check(Path(directory), Path(sys.argv[1]).resolve())
