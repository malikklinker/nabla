"""Observe joined logical element indices in the stock tiled CPU kernels."""
import re
from collections import Counter
from itertools import islice, product
from pathlib import Path
from tempfile import TemporaryDirectory

from check import HERE, HI, KERNELS, LO, TRACE, build_pilot, jit, pattern, reference, transform
from guarded import GUARD, buffer
from schedules import expected_kernel, kernel, witness

FILL, LEFT, RIGHT, READ, WRITE, STATUS, CELL = range(7)


def instrument(loops):
    # Only instrument @named, after tiling and any control edits. The stock
    # dump has one straight-line load/load/load/multiply/add/store update.
    start = loops.index("  func.func @named(")
    end = loops.index("  func.func @guarded(", start)
    body = loops[start:end]
    sites = []

    def probe(match):
        op, view, row, col, ty = match.groups()
        tag = len(sites)
        sites.append((op, view))
        # Element number within the original dense argument, including the
        # dynamic offset of this particular subview and both actual indices.
        return match[0] + f"""
    %base{tag}, %off{tag}, %sizes{tag}:2, %strides{tag}:2 =
        memref.extract_strided_metadata {view} : {ty}
        -> memref<{'i32' if 'xi32' in ty else 'i128'}>, index, index, index, index, index
    %r{tag} = arith.muli {row}, %strides{tag}#0 : index
    %s{tag} = arith.muli {col}, %strides{tag}#1 : index
    %at{tag} = arith.addi %off{tag}, %r{tag} : index
    %elem{tag} = arith.addi %at{tag}, %s{tag} : index
    %wide{tag} = arith.index_castui %elem{tag} : index to i128
    %tag{tag} = arith.constant {tag} : index
    func.call @record(%tag{tag}, %wide{tag}) : (index, i128) -> ()"""

    traced = re.sub(r"memref\.(load|store) (?:%\w+, )?(%\w+)\[(%\w+), (%\w+)\] : (memref<.*>)$",
                    probe, body, flags=re.MULTILINE)
    if (sites != [("store", "%arg2"), ("load", "%subview"), ("load", "%subview_4"),
                  ("load", "%subview_5"), ("store", "%subview_5")]
            or body.count("memref.load") + body.count("memref.store") != len(sites)):
        raise ValueError(("unexpected access sites", sites))
    return loops[:start] + traced + loops[end:]


def caller(exe, m, n, calls):
    # All calls in a sequence reuse exactly one C. Save a snapshot at every
    # status boundary, including rejections and empty reductions.
    initial = [[2**70 + i * n + j for j in range(n)] for i in range(m)]
    cells = [v for row in initial for v in row]
    glob, get = buffer("out", m, n, 128, initial)
    globals_ = [glob]
    body = [f"""
func.func @main() {{
    %zero = arith.constant 0 : index
    %one = arith.constant 1 : index
    %m = arith.constant {m} : index
    %n = arith.constant {n} : index
    %status = arith.constant {STATUS} : index
    %cell = arith.constant {CELL} : index
    %tiled = arith.constant true
    {get}"""]
    snapshots = []
    for t, (a, b, status) in enumerate(calls):
        ka, kb = len(a[0]) if m else len(b), len(b)
        if status == 0:
            if ka != kb or ka > 16:
                raise ValueError("invalid accepted shape")
            cells = reference(exe, a, b, n)
        snapshots.append([(STATUS, status), *((CELL, x) for x in cells)])
        for name, rows, cols, data in [(f"a{t}", m, ka, a), (f"b{t}", kb, n, b)]:
            glob, get = buffer(name, rows, cols, 32, data)
            globals_.append(glob)
            body.append(get)
        body.append(f"""
    %code{t} = func.call @guarded(%a{t}, %b{t}, %out, %tiled)
        : (memref<?x?xi32>, memref<?x?xi32>, memref<?x?xi128>, i1) -> i32
    %wide{t} = arith.extui %code{t} : i32 to i128
    func.call @record(%status, %wide{t}) : (index, i128) -> ()
    scf.for %i = %zero to %m step %one {{
      scf.for %j = %zero to %n step %one {{
        %v = memref.load %out[%i, %j] : memref<?x?xi128>
        func.call @record(%cell, %v) : (index, i128) -> ()
      }}
    }}""")
    return "\n".join([TRACE, *globals_, *body, "    return\n}", "}"]), snapshots


def execute(loops, fixture):
    main, snapshots = fixture
    plain = jit((loops + main).encode())
    if plain != [r for snapshot in snapshots for r in snapshot]:
        raise AssertionError(("unprobed status or cells", plain))
    records = iter(jit((instrument(loops) + main).encode()))
    observed = []
    for call, snapshot in enumerate(snapshots):
        fills, visits = [], []
        for tag, value in records:
            if tag == STATUS:
                if [(tag, value), *islice(records, len(snapshot) - 1)] != snapshot:
                    raise AssertionError(("traced status or cells", call))
                break
            if tag == FILL and not visits:
                fills.append(value)
            elif tag == LEFT:
                group = [(tag, value), *islice(records, 3)]
                if [t for t, _ in group] != [LEFT, RIGHT, READ, WRITE]:
                    raise AssertionError(("broken product record", call, group))
                visits.append(tuple(v for _, v in group))
            else:
                raise AssertionError(("unexpected record", call, tag, value))
        else:
            raise AssertionError(("missing status", call))
        observed.append((Counter(fills), visits))
    if next(records, None) is not None:
        raise AssertionError("trailing records")
    return observed


def rectangle(m, k, n):
    # No loop model, tile sizes, or traversal order in the coverage oracle.
    return [(i * k + p, p * n + j, i * n + j, i * n + j)
            for i, j, p in product(range(m), range(n), range(k))]


def check_coverage(observation, fills, products):
    actual_fills, visits = observation
    for label, expected, actual in [("fills", fills, actual_fills),
                                    ("products", products, Counter(visits))]:
        if actual != expected:
            raise AssertionError((label, "missing", (expected - actual).most_common(3),
                                  "extra", (actual - expected).most_common(3)))


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(("expected one site", old))
    return text.replace(old, new)


def schedule(tmp, sizes, order):
    template = (HERE / "tile.mlir").read_text()
    library = Path(tmp) / "schedule.mlir"
    interchange = " interchange = [2, 0, 1]" if order == "kmn" else ""
    library.write_text(replace_once(template, "tile_sizes [2, 3, 4]",
                                    f"tile_sizes {list(sizes)}{interchange}"))
    loops = transform(KERNELS + GUARD, library)
    # Pin the probe sites, argument identities and arithmetic dataflow.
    if kernel(loops) != expected_kernel(sizes, order):
        raise AssertionError("inspect changed stock kernel before probing")
    return loops.decode().rstrip().removesuffix("}")


def controls(exe, loops):
    # K-first, 5x15x7 only. A repeats along K, B repeats after seven rows
    # and within column pairs. The final product in each dot is zero.
    a = [[i - 3] * 15 for i in range(5)]
    b = [[(p % 7) * (1 + j // 2) for j in range(7)] for p in range(15)]
    fixture = caller(exe, 5, 7, [(a, b, 0)])
    exact = rectangle(5, 15, 7)
    fills = Counter(range(35))
    original, = execute(loops, fixture)
    check_coverage(original, fills, Counter(exact))

    def check(name, changed, predicted, reorder=False):
        actual, = execute(changed, fixture)
        wanted, got = Counter(exact), Counter(predicted)
        check_coverage(actual, fills, got)
        if (wanted == got) != reorder:
            raise AssertionError(("ineffective control", name))
        if reorder:
            first = [x for x, _, _, dest in actual[1] if dest == 0]
            if first != flip or first == [x for x, _, _, w in original[1] if w == 0]:
                raise AssertionError(("expected reversed tiles", first))
        print(name, "missing", (wanted - got).total(), "extra", (got - wanted).total())

    flip = [6, 5, 4, 3, 2, 1, 0, 13, 12, 11, 10, 9, 8, 7, 14]
    check("omit", replace_once(loops, "(7, -d0 + s0)", "(7, -d0 + s0 - 1)"),
          [r for r in exact if r[0] % 15 != 14])
    repeat = replace_once(loops, "subview %arg0[%arg4, %arg3]", "subview %arg0[%arg4, %c0]")
    repeat = replace_once(repeat, "subview %arg1[%arg3, %arg5]", "subview %arg1[%c0, %arg5]")
    check("reuse K origin", repeat,
          [(i * 15 + p % 7, (p % 7) * 7 + j, i * 7 + j, i * 7 + j)
           for i, j, p in product(range(5), range(7), range(15))])

    reverse = replace_once(loops, "%3 = memref.load %subview[%arg6, %arg8]", """
        %last = arith.subi %0, %c1 : index
        %rev = arith.subi %last, %arg8 : index
        %3 = memref.load %subview[%arg6, %rev]""")
    check("reverse A only", reverse,
          [(x // 15 * 15 + flip[x % 15], y, r, w) for x, y, r, w in exact])
    both = replace_once(reverse, "%subview_4[%arg8, %arg7]", "%subview_4[%rev, %arg7]")
    check("reverse both", both, exact, reorder=True)

    # On the last (zero) product swap adjacent columns for the C read,
    # write, or both. The clipped singleton at j=6 maps to itself.
    tail = replace_once(loops, "%3 = memref.load", """
        %last = arith.subi %2, %c1 : index
        %other = arith.subi %last, %arg7 : index
        %tail = arith.cmpi eq, %0, %c1 : index
        %col = arith.select %tail, %other, %arg7 : index
        %3 = memref.load""")
    for name, read, write in [("C read", True, False), ("C write", False, True),
                              ("C both", True, True)]:
        changed = tail
        for op, change in [("load", read), ("store %9,", write)]:
            if change:
                changed = replace_once(changed, f"{op} %subview_5[%arg6, %arg7]",
                                       f"{op} %subview_5[%arg6, %col]")
        predicted = []
        for x, y, r, w in exact:
            i, j = divmod(w, 7)
            if x % 15 == 14 and j < 6:
                other = i * 7 + (j ^ 1)
                if read:
                    r = other
                if write:
                    w = other
            predicted.append((x, y, r, w))
        check(name, changed, predicted)


def check_stale(loops, sequence, baseline):
    # Skip K=16 without changing the status. The previous K=15 result
    # survives, so only the probes distinguish this from a fresh dispatch.
    skipped = replace_once(loops, "scf.if %8 {", """
    %short = arith.cmpi ult, %dim_0, %c16 : index
    %dispatch = arith.andi %8, %short : i1
    scf.if %dispatch {""")
    stale = execute(skipped, sequence)
    if stale == baseline or stale != [*baseline[:2], (Counter(), []), *baseline[3:]]:
        raise AssertionError("expected only the third call to lose its work")
    print("skipped K=16 with unchanged cells, missing 35 fills and 560 products")


def main():
    with TemporaryDirectory() as tmp:
        exe = build_pilot(tmp)
        a, b, n = witness()
        padded = [row + [0] for row in a]
        longer = b + [[HI] * n]
        sequence = caller(exe, 5, n, [
            (a, b, 0), (a, longer, 3), (padded, longer, 0),
            (padded, longer + [[LO] * n], 2), ([[]] * 5, [], 0),
        ])
        fixtures = [(sequence, [(5, 15, n), None, (5, 16, n), None, (5, 0, n)])]
        for left, right, cols in [pattern(3, 7, 5), pattern(0, 7, 5), pattern(3, 7, 0),
                                  ([[LO] * 16], [[LO, HI]] * 16, 2)]:
            m = len(left)
            fixtures.append((caller(exe, m, cols, [(left, right, 0)]), [(m, len(right), cols)]))

        orders = set()
        for sizes, order in [((2, 3, 4), "mnk"), ((4, 2, 7), "mnk"), ((4, 2, 7), "kmn")]:
            loops = schedule(tmp, sizes, order)
            total = 0
            for fixture, shapes in fixtures:
                results = execute(loops, fixture)
                for shape, actual in zip(shapes, results, strict=True):
                    m, k, n = shape or (0, 0, 0)
                    check_coverage(actual, Counter(range(m * n)), Counter(rectangle(m, k, n)))
                    total += len(actual[1])
                if fixture is sequence:
                    orders.add(tuple(results[0][1]))
                    if order == "kmn":
                        check_stale(loops, sequence, results)
            print(sizes, order, total, "products matched")
            if order == "kmn":
                controls(exe, loops)
        if len(orders) != 3:
            raise AssertionError("expected three distinct traversals on 5x15x7")


if __name__ == "__main__":
    main()
