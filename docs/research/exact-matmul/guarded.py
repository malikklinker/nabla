"""Exercise a dynamic guard with and without probes on the stock loop dump."""
from functools import cache
from tempfile import TemporaryDirectory

from check import HERE, HI, KERNELS, LO, TRACE, build_pilot, jit, pattern, reference, transform

GUARD = (HERE / "guarded.mlir").read_text()
# Tags in the byte stream from @record. The payload is always signed i128.
SERIAL, TILED, INPUT, READ_C, WRITE_C, STATUS, CELL = range(7)


def observe(loops):
    # Only these three functions are present. Insert probes before appending
    # the caller, so setup and readback cannot count as work by the wrapper.
    lines = []
    sites = []

    def emit(tag, value, narrow=False):
        i = len(sites)
        sites.append(tag)
        lines.append(f"%tag{i} = arith.constant {tag} : index")
        if narrow:
            lines.append(f"%wide{i} = arith.extsi {value} : i32 to i128")
            value = f"%wide{i}"
        lines.append(f"func.call @record(%tag{i}, {value}) : (index, i128) -> ()")

    for line in loops.splitlines():
        lines.append(line)
        if "func.func @serial(" in line or "func.func @named(" in line:
            lines.append("%entered = arith.constant 1 : i128")
            emit(SERIAL if "@serial(" in line else TILED, "%entered")
        elif "memref.load " in line:
            narrow = "xi32" in line
            emit(INPUT if narrow else READ_C, line.split()[0], narrow)
        elif "memref.store " in line:
            emit(WRITE_C, line.split()[1].removesuffix(","))
    return "\n".join(lines), sites


def work(a, b, n, tiled):
    """Expected logical events for serial and stock M2 N3 K4 loops."""
    m, k = len(a), len(b)
    if not tiled:
        yield SERIAL, 1
        for row in a:
            for j in range(n):
                total = 0
                for p, x in enumerate(row):
                    yield INPUT, x
                    yield INPUT, b[p][j]
                    total += x * b[p][j]
                yield WRITE_C, total
        return

    yield TILED, 1
    yield from [(WRITE_C, 0)] * (m * n)
    c = [[0] * n for _ in a]
    for r in range(0, m, 2):
        for s in range(0, n, 3):
            for t in range(0, k, 4):
                for i in range(r, min(r + 2, m)):
                    for j in range(s, min(s + 3, n)):
                        for p in range(t, min(t + 4, k)):
                            yield INPUT, a[i][p]
                            yield INPUT, b[p][j]
                            yield READ_C, c[i][j]
                            c[i][j] += a[i][p] * b[p][j]
                            yield WRITE_C, c[i][j]


def buffer(name, rows, cols, bits, data):
    ty = f"memref<{rows}x{cols}xi{bits}>"
    const = "constant " if bits == 32 else ""
    glob = f'memref.global "private" {const}@{name} : {ty} = dense<{data if rows * cols else ""}>'
    get = f"""
    %{name}0 = memref.get_global @{name} : {ty}
    %{name} = memref.cast %{name}0 : {ty} to memref<?x?xi{bits}>"""
    return glob, get


def caller(m, ka, kb, n, rows, cols, a, b, outputs):
    buffers = [buffer("a", m, ka, 32, a), buffer("b", kb, n, 32, b)]
    calls = []
    for t, data in enumerate(outputs):
        buffers.append(buffer(f"out{t}", rows, cols, 128, data))
        calls.append(f"""
    %mode{t} = arith.constant {t} : i1
    %code{t} = func.call @guarded(%a, %b, %out{t}, %mode{t})
        : (memref<?x?xi32>, memref<?x?xi32>, memref<?x?xi128>, i1) -> i32
    %wide{t} = arith.extui %code{t} : i32 to i128
    func.call @record(%status, %wide{t}) : (index, i128) -> ()
    scf.for %i = %zero to %rows step %one {{
      scf.for %j = %zero to %cols step %one {{
        %v = memref.load %out{t}[%i, %j] : memref<?x?xi128>
        func.call @record(%cell, %v) : (index, i128) -> ()
      }}
    }}""")
    return "\n".join(g for g, _ in buffers) + f"""
func.func @main() {{
    %zero = arith.constant 0 : index
    %one = arith.constant 1 : index
    %rows = arith.constant {rows} : index
    %cols = arith.constant {cols} : index
    %status = arith.constant {STATUS} : index
    %cell = arith.constant {CELL} : index
    {''.join(get for _, get in buffers)}
    {''.join(calls)}
    return
}}
"""


# Only for 1x17, 17x1, 1x1. Touch one element of each buffer before
# validation, then undo the writes. Status and final cells miss this bug.
EARLY = """
  %x = memref.load %a[%zero, %zero] : memref<?x?xi32>
  %y = memref.load %b[%zero, %zero] : memref<?x?xi32>
  %old = memref.load %c[%zero, %zero] : memref<?x?xi128>
  %init = arith.constant 0 : i128
  linalg.fill ins(%init : i128) outs(%c : memref<?x?xi128>)
  %wx = arith.extsi %x : i32 to i128
  %wy = arith.extsi %y : i32 to i128
  %product = arith.muli %wx, %wy : i128
  memref.store %product, %c[%zero, %zero] : memref<?x?xi128>
  memref.store %old, %c[%zero, %zero] : memref<?x?xi128>
"""


@cache
def kernels(control=False):
    guard = GUARD
    if control:
        guard = guard.replace("  %one =", EARLY + "  %one =")
    loops = transform(KERNELS + guard, HERE / "tile.mlir").decode()
    body, end = loops.rstrip().rsplit("}", 1)
    traced, sites = observe(body)
    expected = [SERIAL, INPUT, INPUT, WRITE_C, TILED, WRITE_C, INPUT, INPUT, READ_C, WRITE_C]
    if control:
        expected += [INPUT, INPUT, READ_C, WRITE_C, WRITE_C, WRITE_C]
    if end or sites != expected:
        raise AssertionError(("unexpected loop dump", sites))
    return body, traced


def check(exe, shape, status, values=None, control=False):
    m, ka, kb, n, rows, cols = shape
    if control and shape != (1, 17, 17, 1, 1, 1):
        raise ValueError("control needs the nonempty singleton destination")
    a, _, _ = pattern(m, ka, n)
    _, b, _ = pattern(m, kb, n)
    if values is not None:
        a, b = values
    exact = reference(exe, a, b, n) if status == 0 else None
    outputs = [[[(1 - 2 * t) * (2**70 + i * cols + j) for j in range(cols)]
                for i in range(rows)] for t in range(2)]
    main = caller(*shape, a, b, outputs)
    for traced, body in enumerate(kernels(control)):
        expected = []
        for t, data in enumerate(outputs):
            if traced and status == 0:
                expected.extend(work(a, b, n, t))
            if traced and control:
                expected.extend([(INPUT, 1), (INPUT, 2), (READ_C, data[0][0]),
                                 (WRITE_C, 0), (WRITE_C, 2), (WRITE_C, data[0][0])])
            expected.append((STATUS, status))
            cells = exact if status == 0 else [v for row in data for v in row]
            expected.extend((CELL, x) for x in cells)
        records = jit((body + TRACE + main + "}").encode())
        if records != expected:
            raise AssertionError((shape, traced, control, expected, records))
    print(shape, "status", status, "events across both calls",
          len(records) - 2 * (1 + rows * cols), "early work" if control else "")


def main():
    with TemporaryDirectory() as tmp:
        exe = build_pilot(tmp)
        for m, k, n in [(3, 7, 5), (17, 1, 1), (1, 1, 17),
                        (2, 0, 3), (0, 7, 5), (3, 7, 0), (0, 0, 0)]:
            check(exe, (m, k, k, n, m, n), 0)
        check(exe, (1, 16, 16, 2, 1, 2), 0, ([[LO] * 16], [[LO, HI]] * 16))
        check(exe, (1, 2, 2, 1, 1, 1), 0, ([[3, -2]], [[2], [3]]))
        # Each pair is A rows/columns, B rows/columns, C rows/columns.
        for shape in [(2, 3, 4, 5, 2, 5), (2, 4, 3, 5, 2, 5),
                      (2, 3, 3, 5, 3, 5), (2, 3, 3, 5, 1, 5),
                      (2, 3, 3, 5, 2, 6), (2, 3, 3, 5, 2, 4),
                      (2, 3, 3, 5, 5, 2), (2, 0, 0, 5, 2, 6),
                      (2, 0, 1, 5, 2, 5), (0, 3, 3, 5, 0, 4)]:
            check(exe, shape, 3)
        for shape in [(2, 16, 17, 5, 2, 5), (2, 17, 16, 5, 2, 5),
                      (0, 17, 17, 5, 0, 5), (1, 17, 17, 1, 1, 1)]:
            check(exe, shape, 2)
        check(exe, (1, 17, 17, 1, 1, 1), 2, control=True)


if __name__ == "__main__":
    main()
