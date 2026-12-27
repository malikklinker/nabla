"""Optional checked snapshot experiment. Run from the repository root."""
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from check import HERE, expressions, jit_module, literal, oracles, pairs, run, wrap

HEADER = "fn probe(x: i64, y: i64) -> i64 := "
TOO_LARGE = ("x + y * (x - 2)", "x < y || x == 0 && !y")
# Only the native reference sees the reversed source. Both snapshots come
# from the same lowering of ORIGINAL, and both go through verify.
ORIGINAL = "(y - x) * x + y"
SWAPPED = "(x - y) * x + y"
fixtures = [(expr, f) for expr, f in zip(expressions, oracles, strict=True)
            if expr not in TOO_LARGE]
fixtures.extend([
    ("y", lambda x, y: y),
    ("x + y < 0", lambda x, y: wrap(x + y) < 0),
    ("x < y || !x", lambda x, y: x < y or not x),
    (ORIGINAL, lambda x, y: (y - x) * x + y),
    (SWAPPED, lambda x, y: (x - y) * x + y),
])


def build(work, calls):
    # Use the same module layout as tests/ir/frozen/check.sh.
    for path in Path("compiler").glob("*.nbl"):
        shutil.copy(path, work)
    for name in ("freeze", "verify"):
        shutil.copy(Path("tests/ir/frozen") / f"{name}.nbl", work)
    for name in ("adapter", "frozen", "unchecked"):
        shutil.copy(HERE / f"{name}.nbl", work)
    native = [f"fn f{i}(x: i64, y: i64) -> i64 := {expr};"
              for i, (expr, _) in enumerate(fixtures)]
    native.append("fn main() -> i64 {")
    native.extend(f"decimal({name}({literal(x)}, {literal(y)})); put(10);"
                  for name, x, y in calls)
    native.append("return 0; }")
    (work / "native.nbl").write_text("\n".join(native))
    run("bash", HERE / "first.sh", work, "frozen")
    run(os.environ.get("CC", "cc"), "-shared", "-fPIC", HERE / "report.c",
        "-o", work / "report.so")


def snapshots(probe):
    rejected = [(expr, 2, "") for expr in TOO_LARGE]
    rejected.append(("0 && put(65)", 1, "pure i64 expression"))
    for expr, status, reason in rejected:
        result = subprocess.run([probe], input=HEADER + expr + ";", text=True, capture_output=True)
        if result.returncode != status or result.stdout or reason not in result.stderr:
            raise SystemExit(f"unexpected rejection for {expr}: {result}")

    before, after = [], []
    # The final two reference functions share one probe invocation.
    for i, (expr, _) in enumerate(fixtures[:-1]):
        control = expr == ORIGINAL
        text = run(probe, data=HEADER + expr + ("; swap" if control else ";"))
        # Separate complete functions and give each a unique symbol for batching.
        # Keep both outputs, including every operand and return, as emitted.
        marker = "func.func @probe"
        prefix, *bodies = text.split(marker)
        count = 2 if control else 1
        if prefix or len(bodies) != 2 * count or bodies[:count] != bodies[count:]:
            raise SystemExit(f"missing or changed snapshot after overwrite: {expr}")
        for j in range(count):
            before.append(f"func.func @f{i+j}" + bodies[j])
            after.append(f"func.func @f{i+j}" + bodies[count+j])
    return "".join(before), "".join(after)


def check(work):
    calls = [(f"f{i}", x, y) for i in range(len(fixtures)) for x, y in pairs]
    expected = [wrap(f(x, y)) for _, f in fixtures for x, y in pairs]
    build(work, calls)
    previous = None
    for generation in ("first", "second"):
        modules = snapshots(work / f"{generation}.frozen")
        if previous is not None and modules != previous:
            raise SystemExit("compiler generations disagree on snapshot MLIR")
        previous = modules
        outputs = {
            "native": run(work / f"{generation}.native"),
            "before": jit_module(modules[0], calls, work / "report.so"),
            "after": jit_module(modules[1], calls, work / "report.so"),
        }
        for label, output in outputs.items():
            rows = output.splitlines(keepends=True)
            for call, row, want in zip(calls, rows, expected, strict=True):
                if row != f"{want}\n":
                    raise SystemExit(f"{generation} {label} {call}: got {row!r}, expected {want}")
        # A low-byte comparison would miss this change. Require a witness
        # even if the corpus or either reference expression changes later.
        witness = [calls.index((f"f{i}", 2**32, 1)) for i in (len(fixtures)-2, len(fixtures)-1)]
        after = outputs["after"].splitlines()
        original, swapped = (int(after[i]) for i in witness)
        if original == swapped or original % 256 != swapped % 256:
            raise SystemExit("expected a distinct full-width control with the same low byte")
        print(f"{generation}: after overwrite at (4294967296, 1): {original}, swapped {swapped}")
        print(f"{generation}: {len(calls)} signed i64 results per phase matched native and Python")
        print(f"{generation}: rejected unchecked input, two over-capacity bodies and a skipped call")


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        check(Path(directory))
