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
    return bytes(output), x


def paths(report):
    # A decimal field per byte, then the complete result. LF and NUL in
    # the trace cannot be confused with delimiters or a return value.
    rows = report.splitlines()
    expect("zero and nonzero paths", len(rows), 2)
    for row in rows:
        *writes, result = map(int, row.split())
        yield bytes(writes), result


def compare(validator, module, obligations, changes):
    mismatches = {}
    for name, expected in obligations.items():
        report = run(validator, module, "--observe", f"chain_{name}")
        for truth, actual in enumerate(paths(report)):
            if actual != expected[truth]:
                mismatches[name, truth] = actual
    expect("source vs parsed MLIR differences", mismatches, changes)


def expected_row(x, programs, changes):
    row = bytearray()
    for name, _, steps in programs:
        writes, result = changes.get((name, int(bool(x))), reference(x, steps))
        row.extend(writes + f"{result}\n".encode())
    return bytes(row)


def replay(tmp, module, programs, changes):
    exe = build(tmp, module, tmp / "driver.c")
    for x in INPUTS:
        expect(f"MLIR input {x}", run(exe, data=f"{x}\n".encode()),
               expected_row(x, programs, changes))


def prepare(tmp, programs):
    shutil.copytree(ROOT / "compiler", tmp / "compiler")
    shutil.copytree(FIXTURES, tmp / "design")
    for file in ("chain_input.nbl", "chain.nbl", "obligations.nbl", "emit_branch.nbl"):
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
        ("(x)", 1, b"expected at least one logical operator"),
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
                expect("partial output", result.stdout, b"")


def controls(functions):
    # Reuse the original input instead of the first join. For path6
    # (OR, OR, AND) this changes SSA identity but preserves truth.
    edited = functions.copy()

    def replace(name, old, new):
        expect(f"one use in {name}", edited[name].count(old), 1)
        edited[name] = edited[name].replace(old, new)

    for name in ("sequence", "path0", "path6"):
        replace(name, b"%take2 = arith.cmpi ne, %v1,", b"%take2 = arith.cmpi ne, %v0,")
    # Exchange the first two bytes of the all-OR trace, preserving
    # multiplicity and result. Change only the last byte at max depth.
    replace("path7", b"%byte1 = arith.constant 0 ", b"%byte1 = arith.constant 255 ")
    replace("path7", b"%byte2 = arith.constant 255 ", b"%byte2 = arith.constant 0 ")
    replace("many", b"%byte255 = arith.constant 65 ", b"%byte255 = arith.constant 0 ")
    changes = {("sequence", 1): (b"A", 1), ("path0", 1): (b"\x00\xff", 0),
               ("path7", 0): (b"\xff\x00\n", 0), ("many", 0): (b"A" * 254 + b"\0", 0)}
    return edited, changes


def check(tmp, validator):
    programs = list(cases())
    prepare(tmp, programs)
    expected = b"".join(expected_row(x, programs, {}) for x in INPUTS)
    expect("CLI native", run("./nabla", "run", tmp / "native.nbl"), expected)
    module = tmp / "chains.mlir"
    previous = None
    for generation in ("first", "second"):
        probe = tmp / f"{generation}.chain"
        source_probe = tmp / f"{generation}.obligations"
        for executable in (probe, source_probe):
            reject(executable)
            depth_rejections(executable, tmp / generation)
        expect(generation, run(tmp / f"{generation}.native"), expected)

        # Fix both source paths before generating or editing any MLIR.
        obligations = {}
        for name, source, steps in programs:
            obligations[name] = list(paths(run(source_probe, data=source.encode())))
            expect(f"{name} source vs Python", obligations[name],
                   [reference(x, steps) for x in (0, 1)])
        functions = {name: run(probe, data=source.encode()) for name, source, _ in programs}
        if previous is not None:
            expect("MLIR across generations", functions, previous)
        previous = functions
        declaration = b"func.func private @n_put(i64) -> i64\n"
        module.write_bytes(declaration + b"".join(functions.values()))
        if validator:
            for name in FUNCTIONS:
                run(validator, module, name, f"chain_{name}")
            compare(validator, module, obligations, {})
            print(f"{generation}: both parsed paths matched all {len(programs)} source contracts")
        replay(tmp, module, programs, {})
        print(f"{generation}: {len(INPUTS) * len(programs)} native and MLIR results "
              "and exact byte traces matched Python")

        edited, changes = controls(functions)
        module.write_bytes(declaration + b"".join(edited.values()))
        if validator:
            result = subprocess.run([validator, module, "sequence", "chain_sequence"],
                                    capture_output=True)
            expect("stale input readback", result.returncode, 1)
            expect("readback witness", result.stdout, b'zero "B" 0\nnonzero "A" 1\nmismatch\n')
            compare(validator, module, obligations, changes)
            print(f"{generation}: readback caught four changed paths, path6 still matched")
        # Deliberately execute even the mismatches as an independent check.
        replay(tmp, module, programs, changes)
        print(f"{generation}: stale input changed sequence(-7) from AB0 to A1 "
              "and added 0xff to path0(-7) without changing its result")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--readback", type=Path, help="optional compiled validate.cpp")
    with TemporaryDirectory() as directory:
        check(Path(directory), parser.parse_args().readback)
