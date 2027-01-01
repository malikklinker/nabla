"""Compare hosted source, native and stock MLIR objects in fresh processes."""
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from check import HERE, readback, run, wrap
from corpus import literal
from sites import require


# Each row gives the source function, arguments and independent expectation.
# A final string means process failure, with no result for that operation.
MIN, MAX = -(2**63), 2**63 - 1
NEW = ("fresh", 8, 1)
FIRST = ("bytes_new", 9, 1)
SUM = (MAX, 3, MIN, 17)
DOT = (2, -3, 1, 4)
BAD = "invalid handle"
BOUNDS = "word out of bounds"
FULL = "too many buffers"


def cases():
    yield [FIRST, ("fresh", 9, 2), ("store64", 2, 1, MIN, 0),
           ("alias_write", 1, 2, MIN, MIN),
           ("load64", 1, 1, MIN), ("alias_write", 2, 2, MAX, MAX),
           ("read_word", 1, 1, MIN), ("bytes_new", 0, 3)]
    yield [FIRST, ("store64", 1, 1, 7, 0), ("ordered", 1, 13, -13),
           ("ordered", 1, -4, 4), ("load64", 1, 1, -4)]
    # A same-signature call to bytes_len(1) would also return 2 here.
    yield [("bytes_new", 2, 1), ("fresh", 1, 2), ("bytes_new", 0, 3)]
    yield [("arguments", MAX, MIN), ("load64", 1, 0, MIN), ("fresh", 0, 2)]
    yield [("allocate_pair", -1), ("bytes_len", 1, 8), ("bytes_len", 2, 16),
           ("bytes_new", 1, 3)]
    yield [("gate", 0, 99, 1, 0), FIRST, ("gate", 2, 1, 3, 1),
           ("load64", 1, 1, 3), ("gate", MIN, 1, 7, 1), ("load64", 1, 1, 3),
           ("fresh", 0, 3), ("countdown", 1, 0), ("load64", 1, 1, 0)]
    yield [("fresh", 1048576, 1), ("write_word", 1, 1048568, -1, 0),
           ("read_word", 1, 1048568, -1), ("read_word", 1, 1048569, BOUNDS)]
    yield [FIRST, ("write_word", 1, 1, MAX, 0), ("read_word", 1, 0, -256),
           ("write_word", 1, 0, 0, 0), ("load64", 1, 1, 127 * 2**56)]
    yield [("discard", 8, 1, 0), ("fresh", 0, 2)]
    yield [("discard", 7, 1, BOUNDS)]
    yield [("gate", 1, 99, 0, BAD)]
    yield [NEW, ("fail_order", 1, BOUNDS)]  # before the invalid size
    yield [("write_word", -1, -1, 0, BAD)]
    yield [("read_word", 1, MAX, BAD)]
    for offset in (-1, 1, MAX):
        yield [NEW, ("write_word", 1, offset, 0, BOUNDS)]
        yield [NEW, ("read_word", 1, offset, BOUNDS)]
    for size in (-1, 1048577):
        yield [("fresh", size, "invalid size")]
    yield [("fresh", 0, i) for i in range(1, 9)] + [("fresh", -1, "invalid size")]

    # Original #82 and #83 sources. Check later reads even for zero trips.
    for n in (-1, 0, 1, 2, 3, 4, 5):
        k = n if 1 <= n <= 4 else 0
        total = wrap(sum(SUM[:k]))
        product = wrap(sum(a * b for a, b in zip(SUM[:k], DOT)))
        yield [("sum_words", *SUM, n, total), ("dot_words", *SUM, *DOT, n, product),
               ("load64", 1, 24, SUM[3]), ("read_word", 2, 0, SUM[0]),
               ("read_word", 3, 8, DOT[1]), ("bytes_new", 0, 4)]
    yield [("sum_words", *SUM, 1, SUM[0])] * 8 + [("sum_words", *SUM, 0, FULL)]
    yield [("dot_words", *SUM, *DOT, 1, -2)] * 4 + [("dot_words", *SUM, *DOT, 0, FULL)]


def drivers(work, rows):
    # The C observer calls the three existing runtime functions directly
    # between calls to the lowered source, all linked to one runtime.h.
    host = ['#include "bootstrap/runtime.h"']
    native = ["use storage;", "fn main()->i64 {"]
    body = ["I n_main(void) {"]
    declared = set()
    for i, steps in enumerate(rows):
        native.append(f"if (at(0) == {i}) {{")
        body.append(f"if (n_at(0) == {i}) {{")
        for name, *args, _ in steps:
            text = ", ".join(map(literal, args))
            native.append(f"decimal({name}({text})); put(10);")
            if name in ("bytes_new", "bytes_len", "load64", "store64"):
                symbol = "n_" + name
            else:
                symbol = "nabla_" + name
                if name not in declared:
                    types = ", ".join(["I"] * len(args)) or "void"
                    host.append(f"extern I {symbol}({types});")
                    declared.add(name)
            body.append(f"n_decimal({symbol}({text})); n_put(10);")
        native.append("}")
        body.append("}")
    (work / "host.c").write_text("\n".join(host + body + ["return 0; }"]))
    (work / "native.nbl").write_text("\n".join(native + ["return 0; }"]))


def execute(binary, i):
    result = subprocess.run([binary], input=bytes([i]), capture_output=True, timeout=5)
    return result.returncode, result.stdout, result.stderr


def expected(steps):
    out = "".join(f"{v}\n" for *_, v in steps if isinstance(v, int)).encode()
    last = steps[-1][-1]
    if isinstance(last, str):
        return 1, out, f"E002 storage: {last}\n".encode()
    return 0, out, b""


def build(work, raw, passes):
    lowered = run("mlir-opt", *passes, "--convert-to-llvm", "--reconcile-unrealized-casts", data=raw)
    llvm = run("mlir-translate", "--mlir-to-llvmir", data=lowered)
    obj = work / "storage.o"
    run("llc", "-O2" if passes else "-O0", "-filetype=obj", "-relocation-model=pic", "-o", obj, data=llvm)
    run(os.environ.get("CC", "cc"), "-I.", "-fwrapv", work / "host.c", obj, "-o", work / "cpu")
    return work / "cpu"


def controls(work, raw, rows):
    # The wrong target and wrong alias preserve the immediate result.
    # Only the later host allocation or load distinguishes those edits.
    ordered = raw.split("func.func @nabla_ordered(")[1].split("}")[0]
    lines = ordered.splitlines(keepends=True)
    store, load = [i for i, line in enumerate(lines) if "func.call @n_" in line]
    lines[store - 1:load + 1] = lines[load - 1:load + 1] + lines[store - 1:store + 1]
    edits = [
        (2, {2: 2}, raw.replace("@n_bytes_new(%arg_size)", "@n_bytes_len(%arg_size)") +
         "func.func private @n_bytes_len(i64) -> i64\n"),
        (1, {2: -7, 3: -13}, raw.replace(ordered, "".join(lines))),
        (0, {4: 0, 6: 0}, raw.replace("@n_store64(%arg_h, %v0,", "@n_store64(%arg_other, %v0,", 1)),
    ]
    baseline = readback(raw)
    for i, differences, edit in edits:
        require(readback(edit) != baseline, "missed verifying edit")
        got = execute(build(work, edit, ["--canonicalize", "--cse"]), i)
        changed = rows[i].copy()
        for position, value in differences.items():
            changed[position] = (*changed[position][:-1], value)
        require(got == expected(changed) != expected(rows[i]), ("unexpected control", got))
    print("Detected verifying target, order and alias edits")


def check(work):
    rows = list(cases())
    drivers(work, rows)
    unit = work / "storage.nbl"
    sources = [Path("tests/ir/storage.nbl"), *(HERE.parent / "mlir-control-flow" / f"{name}_words.nbl"
                                             for name in ("sum", "dot"))]
    unit.write_text("\n".join(path.read_text() for path in sources))
    (work / "corpus.nbl").write_text("fn zero()->i64 := 0;")
    run("bash", HERE / "first.sh", work)
    first = run("tools/emit-mlir", work / "mlir", unit)
    second = run("tools/emit-mlir", unit)
    require(first == second, "generations disagree")
    run("./nabla", "build", work / "native.nbl", "-o", work / "second-native")
    for generation, raw, native in [("first", first, "native"), ("second", second, "second-native")]:
        for mode, passes in [("native", None), ("raw", []), ("optimized", ["--canonicalize", "--cse"])]:
            binary = work / native if passes is None else build(work, raw, passes)
            for i, steps in enumerate(rows):
                got = execute(binary, i)
                require(got == expected(steps), (generation, mode, steps, got, expected(steps)))
            print(f"{generation} {mode}: {len(rows)} fresh processes matched status and both streams")
    controls(work, second, rows)


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        check(Path(directory))
