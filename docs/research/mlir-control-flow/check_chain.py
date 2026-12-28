"""Optional typed Nabla expression -> validated branches -> stock MLIR CPU."""
import argparse
from itertools import product
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from check import FIXTURES, FUNCTIONS, HERE, INPUTS, ROOT, build, expect, run


def cases():
    # Reuse the three original functions verbatim. The oracle takes its
    # instructions from this table, never from the parsed tree or MLIR.
    originals = {}
    for file in ("native.nbl", "ordered.nbl"):
        for line in (FIXTURES / file).read_text().split("fn main()")[0].splitlines():
            if line.startswith("fn "):
                originals[line[3:].split("(")[0]] = line
    yield "both", originals["both"], [("&", 65)]
    yield "either", originals["either"], [("|", 66)]
    yield "sequence", originals["sequence"], [("&", 65), ("|", 66)]

    # Cover every three-stage order, repeated writes, NUL, LF, and 0xff.
    for i, ops in enumerate(product("&|", repeat=3)):
        steps = list(zip(ops, (0, 255, 10), strict=True))
        expr = "input"
        for op, byte in steps:
            expr = f"({expr} {op * 2} put({byte}))"
        yield f"path{i}", f"fn path{i}(input: i64) -> i64 := {expr};", steps
    yield "again", """fn again(arg: i64) -> i64 :=
        (arg && put(90)) || // the AND result feeds the first OR
        (put((comptime(45 + 45)))) || put(90) || put(13);""", [
        ("&", 90), ("|", 90), ("|", 90), ("|", 13)]
    # The first call's argument reaches the native depth limit of 256.
    yield "many", "fn many(x: i64) -> i64 := x" + " || put(65)" * 255 + ";", [("|", 65)] * 255


def reference(x, steps):
    output = bytearray()
    for op, byte in steps:
        if (op == "&" and x) or (op == "|" and not x):
            output.append(byte)
            x = 0  # successful put
        else:
            x = int(bool(x))
    return bytes(output) + f"{x}\n".encode()


def prepare(tmp, programs):
    shutil.copytree(ROOT / "compiler", tmp / "compiler")
    shutil.copytree(FIXTURES, tmp / "design")
    for file in ("chain.nbl", "emit_branch.nbl"):
        shutil.copy(HERE / file, tmp)
    shutil.copy(HERE / "unvalidated.nbl", tmp / "unchecked.nbl")
    native = [source for _, source, _ in programs]
    native.append("fn main() -> i64 {")
    for x in INPUTS:
        literal = str(x) if x >= 0 else f"0 - {-x - 1} - 1"
        for name, _, _ in programs:
            native.append(f"decimal({name}({literal})); put(10);")
    native.append("return 0; }")
    (tmp / "native.nbl").write_text("\n".join(native))
    run("bash", HERE.parent / "scalar-mlir/first.sh", tmp, "chain")

    driver = ['#include "bootstrap/runtime.h"']
    driver.extend(f"I chain_{name}(I);" for name, _, _ in programs)
    driver.append('I n_main(void) { I x; if (scanf("%lld", &x) != 1) return 1;')
    driver.extend(f"n_decimal(chain_{name}(x)); n_put(10);" for name, _, _ in programs)
    driver.append("return 0; }")
    (tmp / "driver.c").write_text("\n".join(driver))


def reject(probe):
    for expr, code, reason in [
        ("x && put(65) || put(256)", 2, b""),
        ("x || put(comptime(0 - 1))", 2, b""),
        ("x && put(1) || put(x)", 1, b"expected constant byte"),
        ("x || put(1) && put(2)", 1, b"expected put on the right"),
        ("x && put(1) || decimal(2)", 1, b"expected put on the right"),
        ("x + put(2)", 1, b"expected logical operator"),
        ("put(1) && put(2)", 1, b"starting at parameter"),
        ("x && put(65); x", 1, b"unexpected trailing input"),
        ("x || put()", 1, b"wrong argument count"),
        ("other || put(1)", 1, b"unknown name"),
    ]:
        source = f"fn f(x: i64) -> i64 := {expr};"
        result = subprocess.run([probe], input=source.encode(), capture_output=True)
        if result.returncode != code or reason not in result.stderr or result.stdout:
            raise SystemExit(f"unexpected rejection for {source}: {result}")


def depth_rejections(probe, compiler):
    # These all parse, but the deepest node in the completed tree is at 257.
    for prefix in ("x || put(65) || put(65)", "(x || put(65))",
                   "x || (put(65))", "x || put((65))"):
        expr = prefix + " || put(65)" * 254
        source = f"fn many(x: i64) -> i64 := {expr};".encode()
        for executable, data in [(probe, source), (compiler, source + b"fn main() -> i64 := 0;")]:
            result = subprocess.run([executable], input=data, capture_output=True)
            expect(f"{executable.name} depth status", result.returncode, 1)
            if b"expression nesting limit" not in result.stderr:
                raise SystemExit(f"unexpected depth diagnostic: {result.stderr!r}")
            if executable == probe:
                expect("partial MLIR", result.stdout, b"")


def check(tmp, validator):
    programs = list(cases())
    prepare(tmp, programs)
    rows = {x: b"".join(reference(x, steps) for _, _, steps in programs) for x in INPUTS}
    expected = b"".join(rows.values())
    expect("CLI native", run("./nabla", "run", tmp / "native.nbl"), expected)
    module = tmp / "chains.mlir"
    previous = None
    for generation in ("first", "second"):
        probe = tmp / f"{generation}.chain"
        reject(probe)
        depth_rejections(probe, tmp / generation)
        expect(generation, run(tmp / f"{generation}.native"), expected)
        functions = {name: run(probe, data=source.encode()) for name, source, _ in programs}
        if previous is not None:
            expect("MLIR across generations", functions, previous)
        previous = functions
        declaration = b"func.func private @n_put(i64) -> i64\n"
        module.write_bytes(declaration + b"".join(functions.values()))
        if validator:
            for name in FUNCTIONS:
                run(validator, module, name, f"chain_{name}")
        exe = build(tmp, module, tmp / "driver.c")
        for x in INPUTS:
            expect(f"{generation} MLIR input {x}", run(exe, data=f"{x}\n".encode()), rows[x])
        print(f"{generation}: {len(INPUTS) * len(programs)} native and MLIR results "
              "and exact byte traces matched Python")

        # Both individual branches passed validate. Break only their connection.
        site = b"%take2 = arith.cmpi ne, %v1,"
        edited = functions.copy()
        for name in ("sequence", "path0"):
            expect(f"one use in {name}", functions[name].count(site), 1)
            edited[name] = functions[name].replace(site, site.replace(b"%v1", b"%v0"))
        module.write_bytes(declaration + b"".join(edited.values()))
        if validator:
            result = subprocess.run([validator, module, "sequence", "chain_sequence"],
                                    capture_output=True)
            expect("stale input readback", result.returncode, 1)
            expect("readback witness", result.stdout, b'zero "B" 0\nnonzero "A" 1\nmismatch\n')
        exe = build(tmp, module, tmp / "driver.c")
        expect("zero control", run(exe, data=b"0\n"), rows[0])
        # path0 is three ANDs. Retesting -7 writes an extra 0xff but
        # keeps the return at zero, invisible to a value-only comparison.
        changed = {"sequence": b"A1\n", "path0": b"\x00\xff0\n"}
        witness = b"".join(changed.get(name, reference(-7, steps)) for name, _, steps in programs)
        expect("stale input", run(exe, data=b"-7\n"), witness)
        print(f"{generation}: stale input changed sequence(-7) from AB0 to A1 "
              "and added 0xff to path0(-7) without changing its result")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--readback", type=Path, help="optional compiled validate.cpp")
    with TemporaryDirectory() as directory:
        check(Path(directory), parser.parse_args().readback)
