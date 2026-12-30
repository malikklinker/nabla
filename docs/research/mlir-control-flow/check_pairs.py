"""Compare parsed wrapping products and the ordered reads that feed them."""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from capture import capture, prepare_probe
from check import HERE, expect, run
from check_loop import rows, signed
from check_statements import change
from check_words import MAX, MIN, cpu, load_sites, samples
from statements import lower, translate


DOT = (HERE / "dot_words.nbl").read_text()
# Interleave stores, exchange two values and read the right suffix first.
stores = [line for line in DOT.splitlines() if "store64" in line]
CROSS = change(DOT, "dot_words", "cross_words")
CROSS = change(CROSS, "\n".join(stores), "\n".join(stores[i] for i in (7, 1, 4, 3, 6, 0, 5, 2)))
CROSS = change(change(CROSS, "0, e);", "0, h);"), "24, h);", "24, e);")
CROSS = change(CROSS, "load64(left, (i - 1) * 8) * load64(right, (i - 1) * 8)",
               "load64(right, (4 - i) * 8) * load64(left, (i - 1) * 8)")
SOURCE = (DOT + CROSS).encode()

VECTORS = [
    (1, 2, 3, 4, 5, 6, 7, 8),
    (MIN, MAX, -1, 0, -1, 2, MIN, MAX),
    (MAX, 1, -9, MIN, 1, 1, -3, 2),
    (-(2**31),) * 8,
    (7,) * 8,
    (0, 0, 0, 0, 1, -1, 2, -2),
]
CASES = [(*v, n) for v in VECTORS for n in (MIN, -1, *range(6), MAX)]


def reference(a, b, c, d, e, f, g, h, n, *, cross=False, wrong=False):
    left = (a, b, c, d)
    right = (h, f, g, e) if cross else (e, f, g, h)
    total = 0
    reads = []
    count = n if 1 <= n <= 4 else 0
    for i in reversed(range(count)):
        j = 3 - i if cross else i
        first = (0, 8 * i, left[i])
        second = (1, 8 * j, right[j])
        if cross:
            first, second = second, first
        if wrong:
            second = first
        reads.extend((*first, *second))
        total = signed(total + signed(first[2] * second[2]))
    return [total, *reads, total]


def native():
    parts = [SOURCE.decode(), """fn observe(left: i64, right: i64, base: i64, offset: i64) -> i64 {
    if (base != left && base != right) { fail("unknown buffer"); }
    let value = load64(base, offset);
    decimal(base == right); put(32); decimal(offset); put(32); decimal(value); put(32);
    return value;
}"""]
    names = ("dot_words", "cross_words")
    for name, source in zip(names, (DOT, CROSS), strict=True):
        traced = change(source, f"fn {name}", f"fn trace_{name}")
        parts.append(traced.replace("load64(", "observe(left, right, "))
    return samples(parts, names, "abcdefghn", CASES)


def reject(probe):
    for old, new in [
        ("let right", "var right"), ("right = bytes_new(32)", "right = left"),
        ("right = bytes_new(32)", "right = bytes_new(24)"),
        ("store64(right, 0, e);", ""), ("right, 0, e", "left, 0, e"),
        ("right, 8, f", "right, 16, f"), ("right, 8, f", "right, 9, f"),
        ("right, 8, f", "right, 32, f"), ("right, 8, f", "right, 8, right"),
        ("right, 8, f", "right, n, f"), ("right, 8, f", "right, 8, load64(left, 0)"),
        ("n < 5", "n < 6"), ("n < 5", "a < 5"), ("i > 0", "i >= 0"),
        ("i - 1;", "i - 2;"), ("load64(right", "load64(left"), ("load64(left", "load64(a"),
        ("right, (i - 1)", "right, (i - 2)"), ("left, (i - 1)", "left, (4 - n)"),
        ("* 8);", "* 16);"), ("* load64", "+ load64"), ("total +", "total -"),
        ("var i", "put(0); var i"), ("var i", "store64(left, 0, a); var i"),
        ("return total", "bytes_resize(right, 0); return total"),
        ("return total", "return total + load64(right, 0)"),
    ]:
        try:
            translate(probe, (CROSS + change(DOT, old, new)).encode(), words=True)
        except ValueError as error:
            if not str(error):
                raise AssertionError("missing diagnostic") from error
            continue
        raise AssertionError(f"accepted {new}")


def control(tmp, text, expected):
    # Substitute only the second load's base, leaving its index untouched.
    (_, _, left, _), (line, _, right, _) = load_sites(text)
    edited = change(text, line, change(line, right, left))
    actual = cpu(tmp, "dot_words", edited, CASES, paired=True)
    expect("substitution", actual, [reference(*case, wrong=True) for case in CASES])
    changed = [(a, b) for a, b in zip(actual, expected, strict=True) if a[1:-1] != b[1:-1]]
    hidden = sum(a[0] == b[0] for a, b in changed)
    expect("changed pairs, unchanged results", (len(changed), hidden), (24, 12))
    return len(changed), hidden


def check(tmp):
    prepare_probe(tmp, words=True)
    (tmp / "native.nbl").write_text(native())
    run("bash", HERE.parent / "scalar-mlir/first.sh", tmp, "statements")
    late = DOT + change(CROSS, "load64(left", "load64(right")
    failed = subprocess.run([sys.executable, "-B", HERE / "statements.py", "--words"],
                            input=late.encode(), capture_output=True)
    expect("late rejection", (failed.returncode, failed.stdout), (1, b""))
    expect("diagnostic", b"one load64 per local buffer" in failed.stderr, True)

    expected = [[reference(*case), reference(*case, cross=True)] for case in CASES]
    previous = None
    for gen in ("first", "second"):
        probe = tmp / f"{gen}.probe"
        native_rows = [rows(run(tmp / f"{gen}.native", data=bytes([i]))) for i in range(len(CASES))]
        expect("native vs wrapping oracle", native_rows, expected)
        reject(probe)
        functions = capture(probe, SOURCE, words=True)
        for fn, order in zip(functions, ((0, 1), (1, 0)), strict=True):
            bindings = [SOURCE.index(name + b" = bytes_new", fn.start)
                        for name in (b"left", b"right")]
            loads = fn.loop.body[0].rhs.children[1].children
            expect("resolved load order", [load.children[0].value for load in loads],
                   [bindings[i] for i in order])
        emitted = translate(probe, SOURCE, words=True)
        run("mlir-opt", data=emitted)
        if previous:
            expect("generations", (functions, emitted), previous)
        previous = functions, emitted
        texts = [lower(fn, words=True) for fn in functions]
        expect("verified module vs CPU inputs", "".join(texts).encode(), emitted)
        for column, (fn, text) in enumerate(zip(functions, texts, strict=True)):
            obligations = [pair[column] for pair in native_rows]
            expect("stock CPU vs native", cpu(tmp, fn.name, text, CASES, paired=True), obligations)
            if not column:
                changed, hidden = control(tmp, text, obligations)
        print(f"{gen}: {2 * len(CASES)} native, Python and stock CPU rows matched; "
              f"{changed} wrong-buffer traces detected, {hidden} with unchanged results")


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        check(Path(directory))
