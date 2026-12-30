"""Optional comparison of bounded native and stock MLIR word reads."""
from dataclasses import replace
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from capture import capture, prepare_probe
from check import HERE, build, expect, run
from check_loop import literal, rows, signed
from check_statements import change
from statements import lower, translate

SUM = (HERE / "sum_words.nbl").read_text()
# Change the stored data, index expression and recurrence in source.
TAIL = (SUM.replace("sum_words", "subtract_tail").replace("0, a);", "0, d);")
        .replace("24, d);", "24, a);").replace("total +", "total -")
        .replace("(i - 1) * 8", "(4 - i) * comptime(2 * 4)"))
SOURCE = (SUM + TAIL).encode()
MIN, MAX = -(2**63), 2**63 - 1
BUFFERS = [(MAX, 1, MIN, -1), (MIN, -1, MAX, 1), (7,) * 4, (0,) * 4,
           (2**48, -2**32, 256, -512)]
CASES = [(*words, n) for words in BUFFERS for n in (MIN, -1, *range(6), MAX)]


def reference(a, b, c, d, n, *, tail=False, wrong=False):
    # Independent contract: reversed prefix or ascending suffix. Each row
    # has the plain result, ordered (byte offset, word) pairs, traced result.
    count = n if 1 <= n <= 4 else 0
    words = (d, b, c, a) if tail else (a, b, c, d)
    indices = range(4 - count, 4) if tail else reversed(range(count))
    reads = [(8 * i, words[i]) for i in ([0] * count if wrong else indices)]
    exact = sum(value for _, value in reads)
    result = signed(-exact if tail else exact)
    return [result, *(item for pair in reads for item in pair), result]


def native():
    parts = [SOURCE.decode(), """fn observe(h: i64, offset: i64) -> i64 {
    let value = load64(h, offset);
    decimal(offset); put(32); decimal(value); put(32);
    return value;
}"""]
    for name, source in (("sum_words", SUM), ("subtract_tail", TAIL)):
        traced = change(source, f"fn {name}", f"fn trace_{name}")
        parts.append(change(traced, "load64(", "observe("))
    return samples(parts, ("sum_words", "subtract_tail"), "abcdn", CASES)


def samples(parts, names, args, cases):
    params = ", ".join(f"{arg}: i64" for arg in args)
    parts.append(f"fn sample({params}) -> i64 {{")
    for name in names:
        call = f"{name}({', '.join(args)})"
        parts.append(f"decimal({call}); put(32); decimal(trace_{call}); put(10);")
    parts += ["return 0; }", "fn main() -> i64 {", "let test = at(0);"]
    # One fresh native process per input, at most eight allocations.
    for i, case in enumerate(cases):
        values = ", ".join(map(literal, case))
        parts.append(f"if (test == {i}) {{ return sample({values}); }}")
    return "\n".join(parts + ["return 1; }"])


def load_sites(text):
    for line in text.splitlines():
        if "memref.load" in line:
            match = re.fullmatch(r"  (%\w+) = memref.load (%\w+)\[(%\w+)\] : memref<4xi64>", line)
            if not match:
                raise AssertionError(f"unexpected load: {line}")
            yield line, *match.groups()


def cpu(tmp, name, text, cases=CASES, *, paired=False):
    # Tag the actual load base by allocation order, even after a control
    # edit. Index and word come directly from the load operand and result.
    bases = re.findall(r"^  (%\w+) = memref.alloca\(\) : memref<4xi64>$", text, re.M)
    sites = list(load_sites(text))
    count = 2 if paired else 1
    expect("allocations and loads", (len(bases), len(sites)), (count, count))
    traced = change(text, f"@{name}(", "@traced(")
    for i, (line, value, base, index) in enumerate(sites):
        traced = change(traced, line, line + f"""
  %tag{i} = arith.constant {bases.index(base)} : i64
  %observed{i} = arith.index_cast {index} : index to i64
  func.call @record(%tag{i}, %observed{i}, {value}) : (i64, i64, i64) -> ()""")
    module = tmp / "words.mlir"
    module.write_text(text + "func.func private @record(i64, i64, i64)\n" + traced)
    args = "abcdefghn" if paired else "abcdn"
    names = ", ".join(args)
    types = ", ".join(["I"] * len(args))
    addresses = ", ".join("&" + arg for arg in args)
    driver = tmp / "words.c"
    driver.write_text(f"""#include "bootstrap/runtime.h"
I {name}({types});
I traced({types});
void record(I tag, I index, I value) {{
    {"n_decimal(tag); n_put(32);" if paired else ""}
    n_decimal(8 * index); n_put(32); n_decimal(value); n_put(32);
}}
I n_main(void) {{
    I {names};
    while (scanf("{'%lld' * len(args)}", {addresses}) == {len(args)}) {{
        n_decimal({name}({names})); n_put(32);
        n_decimal(traced({names})); n_put(10);
    }}
    return 0;
}}
""")
    data = "".join(" ".join(map(str, case)) + "\n" for case in cases).encode()
    return rows(run(build(tmp, module, driver), data=data))


def reject(probe, fn):
    loop = fn.loop
    unsafe = replace(loop, test=replace(loop.test, op=">="))
    try:
        lower(replace(fn, loop=unsafe), words=True)
    except ValueError as error:
        expect("changed test", "bounded counter" in str(error), True)
    else:
        raise AssertionError("accepted modified loop reaching index -1")

    for old, new in [
        ("let h", "var h"), ("bytes_new(32)", "a"), ("bytes_new(32)", "bytes_new(31)"),
        ("store64(h, 8, b);", ""), ("h, 8, b", "h, 0, b"), ("h, 24, d", "h, 25, d"),
        ("h, 16, c", "b, 16, c"), ("h, 8, b", "h, 8, h"),
        ("n < 5", "n < 6"), ("n < 5", "a < 5"), ("i > 0", "i >= 0"),
        ("i - 1;", "i - 2;"), ("total = total", "i = i - 1; total = total"),
        ("load64(h", "load64(a"), ("load64(h", "load64(1"),
        ("(i - 1)", "i"), ("(i - 1)", "(i - 2)"), ("(i - 1)", "(4 - n)"),
        ("* 8)", "* 7)"), ("* 8)", "* 2305843009213693952)"),
        ("total +", "h +"), ("total +", "total + load64(h, 0) +"),
        ("total +", "total + bytes_resize(h, 0) +"), ("return total;", "return h;"),
        ("while (", "bytes_resize(h, 0); while ("), ("while (", "defer step(); while ("),
        ("while (", "store64(h, 0, a); while ("),
        ("total = total + load64(h", "let alias = h; total = total + load64(alias"),
        ("var total = 0", "var total = load64(h, 0)"), ("load64(h,", "load64(h, n,"),
    ]:
        bad = change(SUM, old, new)
        try:
            translate(probe, (TAIL + bad).encode(), words=True)
        except ValueError as error:
            if not str(error):
                raise AssertionError("missing rejection diagnostic") from error
            continue
        raise AssertionError(f"accepted {new}")


def check(tmp):
    prepare_probe(tmp, words=True)
    (tmp / "native.nbl").write_text(native())
    run("bash", HERE.parent / "scalar-mlir/first.sh", tmp, "statements")
    late = TAIL + SUM.replace("n < 5", "n < 6")
    failed = subprocess.run([sys.executable, "-B", HERE / "statements.py", "--words"],
                            input=late.encode(), capture_output=True)
    expect("late rejection", (failed.returncode, failed.stdout), (1, b""))
    expect("diagnostic", b"count < 5" in failed.stderr, True)

    previous = None
    for gen in ("first", "second"):
        probe = tmp / f"{gen}.probe"
        native_rows = [rows(run(tmp / f"{gen}.native", data=bytes([i]))) for i in range(len(CASES))]
        expected = [[reference(*case), reference(*case, tail=True)] for case in CASES]
        expect("native vs exact oracle", native_rows, expected)
        functions = capture(probe, SOURCE, words=True)
        reject(probe, functions[0])
        emitted = translate(probe, SOURCE, words=True)
        run("mlir-opt", data=emitted)
        if previous:
            expect("generations", (functions, emitted), previous)
        previous = functions, emitted
        load = functions[0].loop.body[0].rhs.children[1]
        expect("load site and binding", (load.start, load.children[0].value),
               (SOURCE.index(b"load64"), SOURCE.index(b"h = bytes_new")))
        texts = [lower(fn, words=True) for fn in functions]
        expect("verified module vs CPU inputs", "".join(texts).encode(), emitted)
        for column, text in enumerate(texts):
            name = functions[column].name
            obligations = [pair[column] for pair in native_rows]
            expect("stock CPU vs native", cpu(tmp, name, text), obligations)
            if column:
                continue
            (line, _, _, index), = load_sites(text)
            wrong = change(text, line, "  %wrong = arith.constant 0 : index\n"
                           + line.replace(f"[{index}]", "[%wrong]"))
            edited = cpu(tmp, name, wrong)
            expect("wrong-index prediction", edited, [reference(*case, wrong=True) for case in CASES])
            differences = [(a, b) for a, b in zip(edited, obligations, strict=True) if a != b]
            hidden = sum(a[0] == b[0] for a, b in differences)
            expect("changed traces, same-result changes", (len(differences), hidden), (15, 6))
        print(f"{gen}: {2 * len(CASES)} native, Python and stock CPU rows matched; "
              "15 wrong-index traces detected, 6 with unchanged results")


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        check(Path(directory))
