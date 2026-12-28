"""Run the stock product-width rewrite and controls as separate CPU objects."""
import os
import re
from pathlib import Path
from struct import iter_unpack
from subprocess import PIPE, run
from tempfile import TemporaryDirectory

from check import HERE, HI, KERNELS, LO, TRACE, build_pilot, pattern, reference, transform
from guarded import CELL, GUARD, STATUS, caller

NARROW = "--arith-int-narrowing=int-bitwidths-supported=32,64,128"
DECL = "func.func private @guarded(memref<?x?xi32>, memref<?x?xi32>, memref<?x?xi128>, i1) -> i32\n"


def pipe(source, *args):
    return run(args, input=source, stdout=PIPE, check=True).stdout


def model(wide, variant):
    # Match the two straight-line updates in the stock 19.1.7 printer.
    # Keep result IDs for their users, then let the printer renumber SSA.
    update = re.compile(
        r"(%\w+) = arith.extsi (%\w+) : i32 to i128\s+"
        r"(%\w+) = arith.extsi (%\w+) : i32 to i128\s+"
        r"(%\w+) = arith.muli \1, \3 : i128\s+"
        r"(%\w+) = arith.addi (%\w+), \5 : i128")

    def replace(match):
        x, a, y, b, prod, result, acc = match.groups()
        ty = "i63" if variant == "product63" else "i64"
        ext = "extui" if variant == "unsigned" else "extsi"
        product = f"""{x} = arith.extsi {a} : i32 to {ty}
        {y} = arith.extsi {b} : i32 to {ty}
        {prod} = arith.muli {x}, {y} : {ty}
        """
        if variant == "sum64":
            return product + f"""%low = arith.trunci {acc} : i128 to i64
        %sum = arith.addi %low, {prod} : i64
        {result} = arith.extsi %sum : i64 to i128"""
        return product + f"""%term = arith.{ext} {prod} : {ty} to i128
        {result} = arith.addi {acc}, %term : i128"""

    changed, count = update.subn(replace, wide.decode())
    if count != 2:
        raise AssertionError(("expected serial and tiled updates", count))
    return pipe(changed.encode(), "mlir-opt")


def compile_object(source, obj):
    lowered = pipe(source, "mlir-opt", "--expand-strided-metadata", "--lower-affine",
                   "--convert-scf-to-cf", "--convert-to-llvm", "--reconcile-unrealized-casts")
    llvm = pipe(lowered, "mlir-translate", "--mlir-to-llvmir")
    optimized = pipe(llvm, "opt", "-O3", "-S")
    pipe(optimized, "llc", "-O2", "-filetype=obj", "-o", obj)
    return optimized


def kernels(tmp, *, controls):
    loops = transform(KERNELS + GUARD, HERE / "tile.mlir")
    wide = pipe(loops, "mlir-opt", "--canonicalize")
    narrow = pipe(loops, "mlir-opt", NARROW, "--canonicalize")
    if wide.count(b"memref.subview") != 3 or narrow != model(wide, "narrow"):
        raise AssertionError("expected only two signed product rewrites after tiling")
    objects = {}
    for name, source in (("wide", wide), ("narrow", narrow)):
        obj = tmp / f"{name}.o"
        objects[name] = obj
        llvm = compile_object(source, obj).decode()
        print(name, "optimized LLVM and CPU object")
        for line in llvm.splitlines():
            if line.startswith("define "):
                print(line.split("@")[1].split("(")[0])
            elif re.search(r" (mul nsw i|sext i|add i128 )", line):
                print(line)
        print(pipe(b"", "llvm-size", "-A", obj).decode().strip())
        asm = pipe(b"", "llvm-objdump", "-d", "--no-show-raw-insn", obj).decode().splitlines()
        for i, line in enumerate(asm):
            if line.endswith(">:"):
                print(line)
            elif "adcq" in line:
                print("\n".join(asm[i-6:i+1]))
    if controls:
        for name in ("product63", "sum64", "unsigned"):
            objects[name] = tmp / f"{name}.o"
            compile_object(model(wide, name), objects[name])
    return objects


def link(tmp, main, objects):
    # Keep globals and observations out of the kernel optimizer. Use the
    # same stock lowering for both sides of the dynamic memref calls.
    source = DECL + TRACE + main.replace("@main()", "@fixture()") + """
func.func @main() -> i32 {
  func.call @fixture() : () -> ()
  %ok = arith.constant 0 : i32
  return %ok : i32
}
"""
    driver = tmp / "caller.o"
    compile_object(source.encode(), driver)
    programs = {}
    for name, obj in objects.items():
        programs[name] = tmp / name
        run([os.environ.get("CC", "cc"), "-no-pie", driver, obj, "-o", programs[name]], check=True)
    return programs


def execute(program):
    data = run([program], stdout=PIPE, check=True).stdout
    return [(tag, int.from_bytes(value, "little", signed=True))
            for tag, value in iter_unpack("<B16s", data)]


def signed(x, bits):
    half = 1 << (bits - 1)
    return (x + half) % (2 * half) - half


def predictions(a, b):
    products = [[x * y for x, y in zip(row, col, strict=True)]
                for row in a for col in zip(*b, strict=True)]
    return {
        "product63": [sum(signed(p, 63) for p in cell) for cell in products],
        "sum64": [signed(sum(cell), 64) for cell in products],
        "unsigned": [sum(p % 2**64 for p in cell) for cell in products],
    }


def fixtures():
    # Same row at three prefix lengths. A wrapped sum can recover at K=5.
    for k in (1, 2, 5):
        yield (1, k, k, 1, 1, 1), 0, ([[LO] * k], [[x] for x in [LO, LO, HI, HI, 2][:k]])
    yield (1, 16, 16, 2, 1, 2), 0, ([[LO] * 16], [[LO, HI]] * 16)
    a, b, _ = pattern(3, 7, 5)
    a[-1][-1], b[-1][-2:] = LO, [HI, LO]
    yield (3, 7, 7, 5, 3, 5), 0, (a, b)
    for shape in [(2, 0, 0, 3, 2, 3), (0, 7, 7, 5, 0, 5), (3, 7, 7, 0, 3, 0)]:
        yield shape, 0, None
    for shape in [(2, 7, 6, 5, 2, 5), (2, 0, 0, 3, 2, 4), (2, 7, 7, 5, 3, 5)]:
        yield shape, 3, None
    for shape in [(1, 17, 16, 1, 1, 1), (1, 16, 17, 1, 1, 1),
                  (1, 17, 17, 1, 1, 1), (0, 17, 17, 5, 0, 5)]:
        yield shape, 2, None


def main():
    with TemporaryDirectory() as work:
        tmp = Path(work)
        pilot = build_pilot(tmp)
        objects = kernels(tmp, controls=True)
        distinguished = set()
        for shape, status, values in fixtures():
            m, ka, kb, n, rows, cols = shape
            a, b = values or (pattern(m, ka, n)[0], pattern(m, kb, n)[1])
            exact = reference(pilot, a, b, n) if status == 0 else None
            controls = predictions(a, b) if values else {}
            outputs = [[[(1 - 2 * t) * (2**70 + i * cols + j) for j in range(cols)]
                        for i in range(rows)] for t in range(2)]
            selected = {key: obj for key, obj in objects.items()
                        if key in ("wide", "narrow") or key in controls}
            programs = link(tmp, caller(*shape, a, b, outputs), selected)
            for name, program in programs.items():
                cells = controls.get(name, exact)
                expected = []
                for initial in outputs:
                    expected.append((STATUS, status))
                    result = [v for row in initial for v in row] if status else cells
                    expected.extend((CELL, x) for x in result)
                actual = execute(program)
                if actual != expected:
                    raise AssertionError((name, shape, expected, actual))
                if cells != exact:
                    distinguished.add(name)
            print(shape, status, "exact", exact, "controls", controls)
        if distinguished != {"product63", "sum64", "unsigned"}:
            raise AssertionError(("ineffective controls", distinguished))


if __name__ == "__main__":
    main()
