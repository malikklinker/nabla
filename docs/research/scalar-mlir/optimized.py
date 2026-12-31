"""Finite observation checks on actual tools/emit-mlir output. Run from repo root."""
from itertools import product
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from loops import WALK, walk
from check import HERE, check_rows, jit_module, readback, run, wrap
from corpus import literal, values
from sites import functions, optimize, probe, require

# Each row names an emitted site and its source slots, in declaration order.
# Freeze the smaller views independently of the optimizer output. None = lost.
# Empty tuple = observable test carrying no values.
FULL = {
    "update.join3": ("x", "y", "flag", "a", "b"),
    "nested.join3": ("x", "y", "flag", "put", "side"),
    "nested.join8": ("x", "y", "flag", "put"),
    "nested.join1": ("x", "y", "flag", "put"),
    "nested.join13": ("x", "y", "flag", "put"),
    "walk.loop2": ("x", "y", "n"),
    "rotate.loop1": ("x", "y", "flag"),
    "accumulate.loop2": ("n", "x", "total"),
    "accumulate.loop4": ("n", "x", "total", "i"),
    "accumulate.join7": ("n", "x", "total", "i"),
    "accumulate.join6": ("n", "x", "total", "i"),
    "accumulate.join1": ("n", "x", "total"),
    "empty.loop": (), "empty.loop1": (),
    "pair.join": ("x", "y", "n", "k"),
    "pair.loop3": ("x", "y", "n", "k"),
    "pair.join4": ("x", "y", "n", "k"),
    "pair.loop10": ("x", "y", "n", "k"),
    "vanish.join": ("x", "n"),
}
TAGS = {key: i for i, key in enumerate(FULL, 1)}
NORMAL = {
    **FULL, "update.join3": ("a", "b"),
    "nested.join3": ("x", "y", "put", "side"), "nested.join8": ("y",),
    "nested.join1": ("x", "y", "put"), "nested.join13": ("x", "put"),
    "accumulate.join1": ("n", "total"), "pair.loop10": ("x", "y", "k"),
    "empty.loop": None, "empty.loop1": None, "vanish.join": None,
}
AGGRESSIVE = {
    **NORMAL, "nested.join3": ("put", "side"), "nested.join8": None,
    "nested.join1": ("x", "put"), "nested.join13": ("x",),
    "accumulate.join7": None, "accumulate.join6": ("total",), "pair.join4": None,
}
CANON = "--canonicalize=region-simplify=normal"
SIMPLIFY = "--canonicalize=region-simplify=aggressive"
NORMAL_PASSES = [CANON, "--cse", CANON]
AGGRESSIVE_PASSES = [SIMPLIFY, "--cse", SIMPLIFY]
ENTRY = ("pair.join", "pair.loop3")
PIPELINES = [
    ("raw", [], FULL, None),
    ("CSE", ["--cse"], FULL, None),
    ("normal", NORMAL_PASSES, NORMAL, ENTRY),
    ("aggressive", AGGRESSIVE_PASSES, AGGRESSIVE, ENTRY),
]


def oracle(name, *args):
    """Yield visits in source order, followed by the full signed return."""
    if name == "empty":
        yield ("loop",)
        yield ("loop1",)
        yield 42
    elif name == "vanish":
        x, n = args
        yield "join", wrap(x + (1 if n else -1)), n
        yield n
    elif name == "pair":
        x, y, n, k = args
        x = wrap(x + n) if x else n
        yield "join", x, y, n, k
        for t in range(n, 0, -1):
            yield "loop3", x, y, t, k
            dx = 1 if t == 2 else 3
            x, y = wrap(x + dx), wrap(y + 4 - dx)
            yield "join4", x, y, t, k
        n = min(n, 0)
        yield "loop3", x, y, n, k
        for j in range(k, 0, -1):
            yield "loop10", x, y, n, j
            x, y = y, x
        yield "loop10", x, y, n, min(k, 0)
        yield wrap(x + y)
    elif name == "accumulate":
        n, x = args
        total = 0
        if n < 17:
            while True:
                yield "loop2", n, x, total
                if n <= 0:
                    break
                for i in range(n, 0, -1):
                    yield "loop4", n, x, total, i
                    if i == 2:
                        if x < 0:
                            yield total
                            return
                        yield "join7", n, x, total, i
                        total = wrap(total + x)
                    yield "join6", n, x, total, i
                    total = wrap(total - i)
                yield "loop4", n, x, total, 0
                n -= 1
        yield "join1", n, x, total
        yield wrap(total + n)
    elif name == "walk":
        *states, result = walk(*args)
        for i in range(0, len(states), 3):
            yield "loop2", *states[i:i+3]
        yield result
    else:
        x, y, flag = args
        if name == "rotate":
            yield "loop1", x, y, flag
            if flag:
                yield "loop1", y, x, 0
            yield wrap(2 * x - y) if flag else y
        elif name == "update":
            a = wrap(x - y)
            yield "join3", x, y, flag, a, wrap(y - a) if flag else a
            yield wrap(3 * (x - y)) if flag else x
        elif name == "nested":
            if flag:
                p, side = (x, wrap(y - x)) if x else (y, y)
                yield "join3", x, y, flag, p, side
                p = wrap(p + side)
            elif y:
                yield wrap(x - y)
                return
            else:
                yield "join8", x, y, flag, x
                x = p = wrap(x + 1)
            yield "join1", x, y, flag, p
            if y:
                x = wrap(x + p)
            yield "join13", x, y, flag, p
            yield wrap(x - 2 * p)
        else:
            raise ValueError(name)


def cases():
    yield "empty",
    for x, n in product(values, [-1, 0, 1, 2, 4, 17]):
        yield "accumulate", n, x
        yield "vanish", x, n
    for args in product(values, [-1, 0, 3], [-1, 0, 1]):
        for name in ("rotate", "update", "nested", "walk"):
            yield name, *args
    for args in product(values, [0, 3], [-1, 0, 1, 2, 4], [0, 1, 2]):
        yield "pair", *args


def expected(case, view):
    name = case[0]
    *events, result = oracle(*case)
    for label, *state in events:
        key = name + "." + label
        bindings = dict(zip(FULL[key], state, strict=True))
        if key in view:
            yield TAGS[key]
            yield from (bindings[f] for f in view[key])
    yield 0
    yield result


def trace(ir, cases, library, view):
    calls = [("nabla_" + name, *args) for name, *args in cases]
    output = iter(map(int, jit_module(ir, calls, library).splitlines()))
    for case in cases:
        for i, want in enumerate(expected(case, view)):
            got = next(output, None)
            require(got == want, f"{case} trace word {i}: got {got}, expected {want}")
    require(next(output, None) is None, "trailing trace")


def build(work, rows):
    source = work / "example.nbl"
    source.write_text(Path("tests/ir/joins.nbl").read_text() + WALK +
                      Path("tests/ir/loops.nbl").read_text() + (HERE / "sites.nbl").read_text())
    (work / "corpus.nbl").write_text("fn id(x: i64) -> i64 := x;")
    native = work / "native.nbl"
    body = [f"decimal({name}({', '.join(map(literal, args))})); put(10);" for name, *args, _ in rows]
    native.write_text("use example;\nfn main() -> i64 {\n" + "\n".join(body) + "\nreturn 0; }")
    run("bash", HERE / "first.sh", work)
    first = run("tools/emit-mlir", work / "mlir", source)
    second = run("tools/emit-mlir", source)
    require(first == second, "generations disagree on MLIR")
    check_rows("first native", (work / "first.out").read_text(), rows)
    check_rows("second native", run("./nabla", "run", native), rows)
    reference = (HERE / "joins.mlir").read_text() + (HERE / "loops.mlir").read_text()
    prefix = second.split("func.func @nabla_rotate(")[0]
    require(readback(prefix) == readback(reference), "raw joins or walk readback differs")
    print(f"Both generations: identical MLIR, three raw references and {len(rows)} native results")
    return second


def controls(raw, library):
    def edit(text, old, new):
        require(text.count(old) == 1, f"missing unique edit {old}")
        changed = text.replace(old, new)
        require(readback(text) != readback(changed), f"missed raw edit {old}")
        return changed

    def subset(layout, fn):
        return {k: v for k, v in layout.items() if k.startswith(fn + ".") and v is not None}

    def execute(ir, case):
        name, *args = case
        return list(map(int, jit_module(ir, [("nabla_" + name, *args)], library).splitlines()))

    def decline(named, view, reason):
        try:
            probe(named, view, TAGS)
        except ValueError as exc:
            require(reason in str(exc), str(exc))
        else:
            raise ValueError(f"accepted {reason}")

    # Swap two distinct but equal definitions. CSE erases the distinction.
    update = raw.split("}\n", 1)[0] + "}\n"
    swapped = edit(update, "%v2, %v3 :", "%v3, %v2 :")
    view = subset(FULL, "update")
    case = ("update", 8, 3, 0)
    for passes in ([], ["--cse"]):
        plain, named = optimize(swapped, view, passes)
        trace(probe(named, view, TAGS), [case], library, view)
        require(execute(plain, case) == [8], "unexpected equal swap result")
    require(readback(plain) == readback(run("mlir-opt", "--cse", data=update)),
            "CSE did not coalesce the false edge")

    duplicate = named.replace('loc("update.join3.b")', 'loc("update.join3.a")')
    decline(duplicate, view, "ambiguous")

    pair, vanish = raw[raw.index("func.func @nabla_pair("):].split("}\n", 1)
    pair += "}\n"
    full = subset(FULL, "pair")
    case = ("pair", 1, 0, 2, 1)
    samples = [c for c in cases() if c[0] == "pair"]
    # A new argument-taking block forwards the whole tuple on the backedge.
    relay = """cf.br ^pass(%v21, %v22, %v26, %v24 : i64, i64, i64, i64)
^pass(%a: i64, %b: i64, %c: i64, %d: i64):
  cf.br ^loop3(%a, %b, %c, %d"""
    forwarded = edit(pair, "cf.br ^loop3(%v21, %v22, %v26, %v24", relay)
    for stage, passes, layout, entry in PIPELINES:
        plain, named = optimize(forwarded, full, passes)
        view = subset(layout, "pair")
        trace(probe(named, view, TAGS, entry=entry), samples, library, view)
        if entry:
            require(readback(plain) == readback(run("mlir-opt", *passes, data=pair)),
                    f"{stage}: forwarder survived")
            wrong = execute(probe(named, view, TAGS, entry=ENTRY, wrong=True), case)
            want = list(expected(case, view))
            # Two extra copies of the entry join, one per taken backedge.
            require(len(wrong) == len(want) + 10 and wrong[-2:] == want[-2:],
                    "expected extra join visits with unchanged return")

    # A stale true edge loses one increment. Both swaps preserve the sum.
    # Require a mismatch *before* the terminal tag even for the stale result.
    view = subset(NORMAL, "pair")
    want = list(expected(case, view))
    for old, new, result in [
        ("%v14, %v16,", "%v5, %v16,", 10),
        ("%v14, %v16,", "%v16, %v14,", 11),
        ("%v21, %v22,", "%v22, %v21,", 11),
    ]:
        plain, named = optimize(edit(pair, old, new), full, NORMAL_PASSES)
        actual = execute(probe(named, view, TAGS, entry=ENTRY), case)
        require(execute(plain, case) == [result] and actual[-2:] == [0, result] and
                len(actual) == len(want) and actual[:-2] != want[:-2], f"missed {new}")

    # Unlike a location, an observer introduces a use and an opaque effect.
    plain, named = optimize(vanish, subset(FULL, "vanish"), AGGRESSIVE_PASSES)
    require("cf." not in plain and "arith." not in plain, "expected erased arms")
    decline(named, subset(FULL, "vanish"), "unmapped sites")
    decl = "func.func private @report(i64)"
    early = vanish.replace("  func.return", "  func.call @report(%v4) : (i64) -> ()\n  func.return")
    kept = functions(run("mlir-opt", *AGGRESSIVE_PASSES, data=early + decl))
    require("cf.cond_br" in kept and "call @report" in kept, "expected retained arms")
    for n in (0, 1):
        case = ("vanish", 7, n)
        require(execute(kept.replace(decl, ""), case) == [6 + 2 * n, n], "early observer")
    print("Equal swap coalesced, forwarding matched, wrong map and three edge edits differed")
    print("vanish: early observer retained both arms, late full map declined")


def check(work):
    samples = list(cases())
    rows = []
    visits = []
    for case in samples:
        *events, result = oracle(*case)
        rows.append((*case, result))
        visits.extend(case[0] + "." + event[0] for event in events)
    require(set(visits) == FULL.keys(), "unexercised source sites")
    raw = build(work, rows)
    library = work / "report.so"
    run(os.environ.get("CC", "cc"), "-shared", "-fPIC", HERE / "report.c", "-o", library)
    calls = [("nabla_" + name, *args) for name, *args in samples]
    for stage, passes, layout, entry in PIPELINES:
        plain, named = optimize(raw, FULL, passes)
        check_rows(stage, jit_module(plain, calls, library), rows)
        view = {k: v for k, v in layout.items() if v is not None}
        traced = probe(named, view, TAGS, entry=entry)
        trace(traced, samples, library, view)
        count = sum(key in view for key in visits)
        print(f"{stage}: {len(rows)} CPU results, {count} visits, {len(view)} sites, "
              f"{sum(map(len, view.values()))} slots matched")
    controls(raw, library)


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        check(Path(directory))
