"""Optional bounded reduction through checked snapshots and stock MLIR."""
from itertools import product
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from check import HERE, ROOT, build, expect, run

sys.path.insert(0, str(ROOT / "tests/ir"))
from corpus import literal, values

BASE = (HERE / "reduce.nbl").read_text()
# Vary every expression, including the returned value and the step.
STRIDED = (BASE.replace("17", "comptime(4 + 5)").replace("y > 0", "y > 1")
           .replace("x + y * y", "y - x * 3").replace("y - 1", "y - 2")
           .replace("return x;", "return x + y;"))
PAIRS = list(product(values, [-2**63, -1, *range(18), 2**63 - 1]))
INPUT = "".join(f"{x} {y}\n" for x, y in PAIRS).encode()


def signed(n):
    return (n + 2**63) % 2**64 - 2**63


def reference(x, y, strided, stale=False):
    # Independent of native code, the compiler trees and the emitted MLIR.
    if y >= (9 if strided else 17):
        y = 0
    row = [x, y]
    for i in range(y, 1 if strided else 0, -2 if strided else -1):
        if not stale:
            x = signed(i - 3 * x if strided else x + i * i)
        y = i - (2 if strided else 1)
        row.extend((x, y))
    row.append(signed(x + y) if strided else x)
    return row


def native(source):
    # The real frontend compiles the unmodified function and an observed
    # copy. The observer returns false, so each original test still runs.
    observer = """fn observe(x: i64, y: i64) -> i64 {
    decimal(x); put(32); decimal(y); put(32);
    return 0;
}
"""
    traced = source.replace("fn reduce(", "fn trace(").replace(
        "while (", "while (observe(x, y) || ")
    parts = [source, observer, traced, "fn main() -> i64 {"]
    for x, y in PAIRS:
        args = f"({literal(x)}, {literal(y)})"
        parts.append(f"decimal(reduce{args}); put(32); decimal(trace{args}); put(10);")
    return "\n".join(parts + ["return 0; }"])


def prepare(tmp):
    scalar = HERE.parent / "scalar-mlir"
    for path in (ROOT / "compiler").glob("*.nbl"):
        shutil.copy(path, tmp)
    for name in ("freeze", "verify"):
        shutil.copy(ROOT / f"tests/ir/frozen/{name}.nbl", tmp)
    for name in ("adapter", "unchecked"):
        shutil.copy(scalar / f"{name}.nbl", tmp)
    shutil.copy(HERE / "loop.nbl", tmp)
    (tmp / "native.nbl").write_text(native(BASE))
    (tmp / "strided.nbl").write_text(native(STRIDED))
    run("bash", scalar / "first.sh", tmp, "loop", "strided")
    (tmp / "driver.c").write_text("""#include "bootstrap/runtime.h"
I reduce(I, I);
I n_main(void) {
    I x, y;
    while (scanf("%lld%lld", &x, &y) == 2) {
        n_decimal(reduce(x, y));
        n_put(10);
    }
    return 0;
}
""")


def reject(probe):
    for old, new, status, reason in [
        ("y < 17", "y < 18", 1, b"counter range"),
        ("y > 0", "x > 0", 1, b"counter operation"),
        ("y - 1", "y - 0", 1, b"counter range"),
        ("y - 1", "y + 1", 1, b"counter operation"),
        ("x + y * y", "x + z", 1, b"unknown name"),
        ("x + y * y", "x + y * (y - 1)", 2, b""),
        ("return x;", "return 0 && put(65);", 1, b"pure i64 expression"),
        ("return x;", "return x; x = 1;", 1, b"expected delimiter"),
    ]:
        result = subprocess.run([probe], input=BASE.replace(old, new).encode(), capture_output=True)
        if result.returncode != status or result.stdout or reason not in result.stderr:
            raise SystemExit(f"unexpected probe rejection for {new}: {result}")


def rows(output):
    return [list(map(int, line.split())) for line in output.splitlines()]


def replay(tmp, validator, module, obligations, changes=None):
    run("mlir-opt", module)
    actual = rows(run(validator, module, "--loop", "reduce", data=INPUT))
    differences = {pair: row for pair, row, source in zip(PAIRS, actual, obligations, strict=True)
                   if row != source}
    expect("parsed MLIR vs source differences", differences, changes or {})
    # Lower the very same file, even for deliberate mismatches.
    exe = build(tmp, module, tmp / "driver.c")
    expect("CPU results", run(exe, data=INPUT),
           "".join(f"{row[-1]}\n" for row in actual).encode())


def check(tmp, validator):
    prepare(tmp)
    module = tmp / "loop.mlir"
    for name, source in (("native", BASE), ("strided", STRIDED)):
        expected = [reference(x, y, name == "strided") for x, y in PAIRS]
        cli = run("./nabla", "run", tmp / f"{name}.nbl")
        expect("CLI result and traced source", rows(cli), [[r[-1], *r] for r in expected])
        previous = None
        for generation in ("first", "second"):
            probe = tmp / f"{generation}.loop"
            raw = run(tmp / f"{generation}.{name}")
            expect("native vs CLI", raw, cli)
            obligations = [row[1:] for row in rows(raw)]
            emitted = run(probe, data=source.encode())
            if previous is not None:
                expect("MLIR across generations", emitted, previous)
            previous = emitted
            module.write_bytes(emitted)
            replay(tmp, validator, module, obligations)
            # Two-argument transfers alone do not identify a header. Add
            # one on every visit and then inline the actual leaf helpers.
            header = b"^header(%x: i64, %y: i64):"
            expect("header count", emitted.count(header), 1)
            module.write_bytes(emitted.replace(header, b"""^header(%p0: i64, %p1: i64):
  cf.br ^test(%p0, %p1 : i64, i64)
^test(%x: i64, %y: i64):"""))
            replay(tmp, validator, module, obligations)
            inlined = run("mlir-opt", module, "--inline")
            expect("inlined helpers", b"call @" in inlined, False)
            module.write_bytes(inlined)
            replay(tmp, validator, module, obligations)
            print(f"{generation} {name}: {len(PAIRS)} traces and CPU results matched "
                  "before and after forwarding and inlining")
            if name != "native":
                continue

            reject(probe)
            backedge = b"^header(%acc, %i"
            expect("backedge count", emitted.count(backedge), 1)
            module.write_bytes(emitted.replace(backedge, b"^header(%x, %i"))
            stale = {(x, y): reference(x, y, False, stale=True)
                     for x, y in PAIRS if 1 <= y <= 16}
            replay(tmp, validator, module, obligations, stale)
            print(f"{generation}: stale accumulator changed {len(stale)} traces and results")

            # A zero term changes no returned bit. Observe the extra header
            # visit with y = -1 even when a result-only check would pass.
            expect("test count", emitted.count(b"cmpi sgt,"), 1)
            module.write_bytes(emitted.replace(b"cmpi sgt,", b"cmpi sge,"))
            extra = {pair: [*row[:-1], row[-1], -1, row[-1]]
                     for pair, row in zip(PAIRS, obligations, strict=True) if pair[1] >= 0}
            replay(tmp, validator, module, obligations, extra)
            print(f"{generation}: extra zero term changed {len(extra)} traces, no results")

            # A stalled counter still verifies. Never send it to the CPU.
            module.write_bytes(emitted.replace(backedge, b"^header(%acc, %y"))
            run("mlir-opt", module)
            stalled = subprocess.run([validator, module, "--loop", "reduce"],
                                     input=b"1 1\n", capture_output=True)
            expect("stalled status", stalled.returncode, 2)
            expect("stalled diagnostic", b"path budget" in stalled.stderr, True)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python3 -B check_loop.py PATH_TO_VALIDATOR")
    with TemporaryDirectory() as directory:
        check(Path(directory), Path(sys.argv[1]).resolve())
