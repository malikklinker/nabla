"""Check fallthrough edges separately from observable signed results."""
from itertools import product
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from check import HERE, check_rows, jit_module, readback, run, wrap
from corpus import literal, values

SOURCE = Path("tests/ir/joins.nbl")


def cases():
    # Closed forms over integers. All tests use the original input words.
    for x, y, flag in product(values, repeat=3):
        yield "update", x, y, flag, wrap(3 * (x - y) if flag else x)
        if flag:
            result = x - (y if x else 2 * y)
        else:
            result = x - y if y else -x - 1
        yield "nested", x, y, flag, wrap(result)


def controls(functions, expected, library):
    # Each edit is type correct. With x=2B and y=B the true edge carries
    # (B,0) and the false edge carries distinct definitions of (B,B).
    big = 2**32
    edits = [
        ("%v0, %v1 :", "%arg_x, %v1 :", 1, 4 * big),
        ("%v0, %v1 :", "%v1, %v0 :", 1, big),
        ("%v2, %v3 :", "%v2, %arg_x :", 0, big),
        ("%v2, %v3 :", "%v3, %v2 :", 0, 2 * big),
        ("%v2, %v3 :", "%v2, %v2 :", 0, 2 * big),
    ]
    update, rest = functions.split("}\n", 1)
    for old, new, flag, result in edits:
        if update.count(old) != 1:
            raise SystemExit(f"missing unique control site {old}")
        edited = update.replace(old, new) + "}\n"
        if readback(edited + rest) == expected:
            raise SystemExit(f"missed {new}")
        actual = jit_module(edited, [("nabla_update", 2 * big, big, flag)], library)
        if actual != f"{result}\n":
            raise SystemExit(f"{new}: expected {result}, got {actual!r}")
    bad = update.replace("%v2, %v3 :", "%v0, %v3 :") + "}\n"
    rejected = subprocess.run(["mlir-opt"], input=bad, text=True, capture_output=True)
    if not rejected.returncode or "does not dominate" not in rejected.stderr:
        raise SystemExit("expected dominance rejection for sibling use")
    print("Detected five verifying edge edits (two equal results) and a sibling dominance violation")


def check(work):
    rows = list(cases())
    shutil.copyfile(SOURCE, work / SOURCE.name)
    # first.sh also builds the ordinary scalar frontend on an expression unit.
    (work / "corpus.nbl").write_text("fn id(x: i64) -> i64 := x;")
    native = work / "native.nbl"
    body = [f"decimal({name}({', '.join(map(literal, args))})); put(10);" for name, *args, _ in rows]
    native.write_text("use joins;\nfn main() -> i64 {\n" + "\n".join(body) + "\nreturn 0; }")
    library = work / "report.so"
    run(os.environ.get("CC", "cc"), "-shared", "-fPIC", HERE / "report.c", "-o", library)
    run("bash", HERE / "first.sh", work)
    first = run("tools/emit-mlir", work / "mlir", SOURCE)
    second = run("tools/emit-mlir", SOURCE)
    if first != second:
        raise SystemExit("join output differs across generations")
    expected = readback((HERE / "joins.mlir").read_text())
    calls = [("nabla_" + name, *args) for name, *args, _ in rows]
    for generation, functions, output in [
        ("first", first, (work / "first.out").read_text()),
        ("second", second, run("./nabla", "run", native)),
    ]:
        if readback(functions) != expected:
            raise SystemExit(f"{generation}: join readback mismatch")
        check_rows("native", output, rows)
        check_rows("JIT", jit_module(functions, calls, library), rows)
        print(f"{generation}: readback and {len(rows)} native, Python and CPU results matched")
    controls(second, expected, library)


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        check(Path(directory))
