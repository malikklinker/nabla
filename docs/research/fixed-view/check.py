"""Optional fixed-view experiment. Run from the repository root with LLVM 19."""
from pathlib import Path
import os
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
SCALAR = HERE.parent / "scalar-mlir"
sys.path.insert(0, str(Path("tests/ir").resolve()))
from corpus import literal

MIN, MAX = -(2**63), 2**63 - 1
SOURCE = (HERE / "kernel.nbl").read_text()


def change(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"expected one {old}")
    return text.replace(old, new)


# Vary allocation size, subview origin and size, fill, seed, index, update and result.
SOURCES = {
    "energy": SOURCE,
    "reverse": (SOURCE.replace("scratch, n)", "scratch, n - 1)")
                .replace("start, count)", "start + 1, count - 1)")
                .replace("a + b * i", "b - a * i").replace("sum = 0", "sum = i + 1")
                .replace("view, j)", "view, count - 2 - j)")
                .replace("sum + v * v", "3 * sum - v").replace("return sum;", "return sum + i + j;")),
    "past": change(SOURCE, "view, j)", "view, j + 1)"),
    "negative": change(SOURCE, "view, j)", "view, 0 - j)"),
}

# Capacity (payload bytes), allocated words, window origin/length, intercept, slope.
CASES = [(8*n, n, x, k, a, b)
         for n, x, k in [(0, 0, 0), (1, 0, 1), (2, 0, 2), (5, 1, 3), (5, 2, 3),
                         (5, 5, 0), (5, 0, 0), (17, 2, 14), (32, 0, 32)]
         for a, b in [(1, 2), (12, 0), (-2**31, 0), (MAX, MIN), (MIN, -7)]]
CASES += [(32, n, 0, 0, 1, 2) for n in (MIN, -1, 2**60-1, 2**60, 2**61, MAX)]
CASES += [(32, 4, x, k, 3, -5) for x, k in
          [(-1, 1), (0, -1), (2, 3), (5, 0), (MAX, MAX), (MIN, 1), (1, MAX), (1, MIN)]]
CASES += [(0, 1, 0, 1, 0, 0), (7, 1, 0, 0, 0, 0), (31, 4, -1, -1, 0, 0),
          (39, 5, 0, 5, 1, 2), (41, 5, 0, 5, 1, 2), (8, 0, 0, 1, 1, 2)]


def signed(v):
    return (v + 2**63) % 2**64 - 2**63


def reference(name, cap, n, start, k, a, b):
    # Arbitrary precision for layout and the sum. Never multiply a rejected
    # allocation's elements. Trace only successful reservations and accesses.
    events = []

    def done(status, value=0):
        pair = [status, signed(value)]
        return [pair, events + pair]

    reverse = name == "reverse"
    if reverse:
        n, start, k = signed(n - 1), signed(start + 1), signed(k - 1)
    if not 0 <= 8*n <= MAX:
        return done(1)
    if 8*n > cap:
        return done(2)
    events.extend((1, n, 8*n))
    if not 0 <= start <= start + k <= n:
        return done(3)
    events.extend((2, start, k))
    words = [signed(b - a*i if reverse else a + b*i) for i in range(n)]
    if name == "wrong_value":
        words = [a] * n
    for i, value in enumerate(words):
        events.extend((3, i, value))
    inputs = []
    for j in range(k):
        pos = {"reverse": k-1-j, "past": j+1, "negative": -j, "wrong_index": 0}.get(name, j)
        if not 0 <= pos < k:
            return done(3)
        value = words[start + pos]
        events.extend((4, start + pos, value))
        inputs.append(value)
    if reverse:
        result = (n+1)*3**k - sum(x * 3**(k-1-j) for j, x in enumerate(inputs))
        return done(0, result + n + k)
    return done(0, sum(x*x for x in inputs))


def run(*cmd, data=""):
    return subprocess.run(cmd, input=data, text=True, stdout=subprocess.PIPE,
                          check=True, timeout=180).stdout


def compare(label, output, expected):
    for i, (line, row) in enumerate(zip(output.splitlines(), expected, strict=True)):
        if list(map(int, line.split())) != row:
            raise AssertionError(f"{label} line {i+1}: {line!r} != {row}")


def build(work):
    for path in Path("compiler").glob("*.nbl"):
        shutil.copy(path, work)
    for name in ("words.nbl", "probe.nbl"):
        shutil.copy(HERE / name, work)
    native = ["use words;", (HERE / "native.nbl").read_text()]
    # One marker byte and seven bytes of alignment before the payload.
    body = ["""fn sample(cap: i64, n: i64, start: i64, count: i64, a: i64, b: i64) -> ArenaError!i64 {
    let pool = try arena_new(cap + 8);"""]
    for name, source in SOURCES.items():
        fn = source.split("use words;")[1]
        native.extend([fn.replace("kernel", name),
                       fn.replace("kernel", "trace_" + name).replace("fixed_read(", "traced_read(")
                       .replace("window_length(", "traced_length(")
                       .replace("fixed_new(", "traced_new(").replace("fixed_window(", "traced_window(")
                       .replace("fixed_write(", "traced_write(")])
        for target in (name, "trace_" + name):
            body.append(f"""if (match {target}(pool, n, start, count, a, b) {{
                Ok(v) => success(v), Err(e) => failure(e) }}) {{ return 1; }}
            try arena_reset(pool);""")
    body.extend(["return 0; }", "fn main() -> i64 {"])
    for i, case in enumerate(CASES):
        args = ", ".join(map(literal, case))
        body.append(f"if (at(0) == {i}) {{ return match sample({args}) {{ Ok(v) => v, Err(e) => 1 }}; }}")
    (work / "native.nbl").write_text("\n".join(native + body + ["return 1; }"]))
    run("bash", SCALAR / "first.sh", work, "statements")


def reject(probe):
    edits = [
        ("let view", "var view"), ("let data", "var data"), ("try fixed_new", "fixed_new"),
        ("fixed_window(data", "fixed_window(1"), ("fixed_write(data, i,", "fixed_write(data, i + 1,"),
        ("fixed_read(view", "fixed_read(data"), ("fixed_read(view", "fixed_read(1"),
        ("a + b * i", "bytes_get(1, i)"), ("view, j)", "view, v)"),
        ("sum = 0", "sum = sum"), ("sum + v * v", "sum + 1"),
        ("j = j + 1", "j = j + 2"), ("return sum;", "bytes_resize(data, 8); return sum;"),
        ("return sum;", "let alias = view; return sum;"), ("return sum;", "return 0 && load64(1, 0);"),
        ("return sum;", "return sum; } return 0; //"),
    ] + [("return sum;", f"return {expr};") for expr in ("v", "view", "data", "scratch", "pool", "view.size")]
    cases = [change(SOURCE, old, new) for old, new in edits]
    cases.append(SOURCE.replace("sum + v * v", "v").replace("return sum;", "return j;"))
    for case in cases:
        result = subprocess.run([probe], input=case, text=True, capture_output=True)
        if result.returncode != 1 or result.stdout or not result.stderr:
            raise AssertionError(f"expected clean rejection of {case}: {result}")
    return len(cases)


def native_rejections(work, gen):
    bad = work / "bad.nbl"
    for expr, code in [
        ("bytes_resize(data, 8)", "E020"), ("load64(view, 0)", "E020"),
        ("fixed_read(1, 0)", "E020"), ("fixed_write(view, 0, 1)", "E020"),
        ("view.storage", "E113"),
    ]:
        bad.write_text(f"""use words;
fn bad(data: Words, view: Window) -> i64 := {expr};
fn main() -> i64 := 0;""")
        result = subprocess.run([sys.executable, "tools/modules.py", "--check", work / gen, bad],
                                text=True, capture_output=True)
        if result.returncode != 1 or code not in result.stderr:
            raise AssertionError(f"expected native {code} for {expr}: {result.stderr}")


def instrument(raw):
    # Recover the actual successful access operands AFTER any mutation.
    traced = change(raw, "@kernel(", "@traced(")
    store, = re.findall(r"  memref.store (%\w+), %data\[(%\w+)\] : memref<\?xi64>", traced)
    load, = re.findall(r"  (%\w+) = memref.load %view\[(%\w+)\]", traced)
    sites = {
        " = memref.view ": """
  %grantTag = arith.constant 1 : i64
  %extent = memref.dim %data, %z : memref<?xi64>
  %words = arith.index_cast %extent : index to i64
  func.call @record(%grantTag, %words, %bytes) : (i64, i64, i64) -> ()""",
        " = memref.subview ": """
  %windowTag = arith.constant 2 : i64
  %base, %off, %size, %stride = memref.extract_strided_metadata %view : memref<?xi64, strided<[1], offset: ?>> -> memref<i64>, index, index, index
  %from = arith.index_cast %off : index to i64
  %len = arith.index_cast %size : index to i64
  func.call @record(%windowTag, %from, %len) : (i64, i64, i64) -> ()""",
        "memref.store ": f"""
  %writeTag = arith.constant 3 : i64
  %dest = arith.index_cast {store[1]} : index to i64
  func.call @record(%writeTag, %dest, {store[0]}) : (i64, i64, i64) -> ()""",
        "memref.load ": f"""
  %readTag = arith.constant 4 : i64
  %delta = arith.muli {load[1]}, %stride : index
  %pos = arith.addi %off, %delta : index
  %src = arith.index_cast %pos : index to i64
  func.call @record(%readTag, %src, {load[0]}) : (i64, i64, i64) -> ()""",
    }
    for marker, extra in sites.items():
        line, = [line for line in traced.splitlines() if marker in line]
        traced = change(traced, line, line + extra)
    return raw + "func.func private @record(i64, i64, i64)\n" + traced


def cpu(work, raw, name, passes=()):
    module = run("mlir-opt", *passes, "--expand-strided-metadata", "--convert-scf-to-cf",
                 "--convert-to-llvm", "--reconcile-unrealized-casts", data=instrument(raw))
    llvm = run("mlir-translate", "--mlir-to-llvmir", data=module)
    obj, exe = work / "kernel.o", work / "cpu"
    run("llc", "-O2" if passes else "-O0", "-filetype=obj", "-relocation-model=pic", "-o", obj, data=llvm)
    run(os.environ.get("CC", "cc"), HERE / "cpu.c", obj, "-o", exe)
    data = "".join(" ".join(map(str, case)) + "\n" for case in CASES)
    rows = [row for case in CASES for row in reference(name, *case)]
    compare((name, passes), run(exe, data=data), rows)


def generic(raw):
    return run("mlir-opt", "--mlir-print-op-generic", data=raw)


def check(work):
    build(work)
    model = generic((HERE / "reference.mlir").read_text())
    first = {}
    for gen in ("first", "second"):
        probe = work / f"{gen}.probe"
        rejected = reject(probe)
        native_rejections(work, gen)
        for i, case in enumerate(CASES):
            native = run(work / f"{gen}.native", data=chr(i))
            compare((gen, case), native, [row for name in SOURCES for row in reference(name, *case)])
        for name, source in SOURCES.items():
            raw = run(probe, data=source)
            if first.setdefault(name, raw) != raw:
                raise AssertionError(f"generations disagree for {name}")
            if name == "energy" and generic(raw) != model:
                raise AssertionError("kernel failed positional readback")
            cpu(work, raw, name)
            cpu(work, raw, name, ("--canonicalize", "--cse"))
        print(f"{gen}: {rejected} probe and 5 native rejections, {len(CASES)} cases x {len(SOURCES)} sources matched native, Python and both CPU runs")

    for old, new, prediction in [
        ("%view[%at]", "%view[%z]", "wrong_index"),
        ("store %v1,", "store %arg_a,", "wrong_value"),
        ("^test(%zero, %v2", "^test(%zero, %zero", "energy"),
    ]:
        edit = change(first["energy"], old, new)
        if generic(edit) == model:
            raise AssertionError(f"missed {new}")
        cpu(work, edit, prediction)
        print(f"verifying edit {new}: readback differs, CPU matched {prediction}")


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        check(Path(directory))
