"""Optional four-block fixture experiment. Run from the repository root."""
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from check import HERE, jit_module, run

PURE = [(0, 0), (0, -7), (256, 0), (256, -7), (-3, 9), (-2**63, 0), (0, 2**63 - 1)]
TRACE = [(256, 0), (256, -7), (0, 2**32), (0, 0), (-7, -7)]


def build(work):
    for name in ("verify", "execute", "native", "effects", "native_effects"):
        shutil.copy(Path("tests/ir/diamond") / f"{name}.nbl", work)
    for name in ("diamond", "diamond_probe"):
        shutil.copy(HERE / f"{name}.nbl", work)
    shutil.copy(HERE / "diamond_unchecked.nbl", work / "unchecked.nbl")
    run("bash", HERE / "first.sh", work, "diamond")
    run(os.environ.get("CC", "cc"), "-shared", "-fPIC", HERE / "report.c",
        "-o", work / "report.so")


def expect(label, actual, expected):
    if actual != expected:
        raise SystemExit(f"{label}: got {actual!r}, expected {expected!r}")


def check(work):
    build(work)
    # Independent of both the graph interpreter and the MLIR. Nonzero y
    # chooses the left arm. Only the joined case negates the edge value.
    pure = [value for x, y in PURE for value in (int((x == 0) == (y != 0)), y if y else x)]
    traces = [f"ELJ{y}\n" if y else f"ERJ{x}\n" for x, y in TRACE]
    inverted = ["ELJ0\n", "ERJ-7\n"]
    calls = [(name, x, y) for x, y in PURE for name in ("d0", "d1")]
    calls.extend(("d2", x, y) for x, y in TRACE)
    calls.extend(("d3", x, y) for x, y in TRACE[-2:])
    expected = "".join(f"{value}\n" for value in pure) + "".join(traces + inverted)
    library = work / "report.so"
    previous = None
    for generation in ("first", "second"):
        probe = work / f"{generation}.diamond_probe"
        functions = run(probe)
        if previous is not None:
            expect("MLIR across generations", functions, previous)
        previous = functions
        expect("checked and native pure", run(probe, data="pure"),
               "".join(f"{value}\n{value}\n" for value in pure))
        expect("native effects", run(work / f"{generation}.native_effects"), "".join(traces))
        expect("checked effects", run(work / f"{generation}.effects"), "".join(traces + inverted))
        expect("JIT", jit_module(functions, calls, library), expected)

        # Change just the traced original's left edge after emission. The
        # graph and its checked execution are untouched. Reverify and JIT.
        start = functions.index("func.func @d2(")
        end = functions.index("func.func @d3(")
        body = functions[start:end]
        edge = "cf.br ^join(%y : i64)"
        expect("left parameter edge count", body.count(edge), 1)
        wrong = functions[:start] + body.replace(edge, "cf.br ^join(%x : i64)") + functions[end:]
        expect("wrong edge", jit_module(wrong, [("d2", 0, 2**32)], library), "ELJ0\n")
        print(f"{generation}: {len(pure)} pure and {len(traces)} traced JIT rows matched "
              "checked execution, native and Python")
        print(f"{generation}: inverted branch ERJ0 -> ELJ0, ELJ-7 -> ERJ-7, "
              "wrong left edge ELJ4294967296 -> ELJ0")


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        check(Path(directory))
