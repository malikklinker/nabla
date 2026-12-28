"""Check stock tile sizes and interchange against a loop model and exact cells."""
from difflib import unified_diff
from pathlib import Path
from subprocess import PIPE, run
from tempfile import TemporaryDirectory

from check import HERE, build_pilot, cases, compare, jit, module, pattern, reference, transform


def expected_kernel(sizes, order):
    # Write the expected loop nest directly, without linalg or the transform.
    # Let the same stock printer assign SSA names and affine map aliases.
    steps = dict(zip("mnk", sizes, strict=True))
    constants = [f"%s{x} = arith.constant {steps[x]} : index" for x in reversed(order)]
    outer = [f"scf.for %o{x} = %zero to %{x} step %s{x} {{" for x in order]
    clips = [f"%t{x} = affine.min affine_map<(d0)[s0] -> ({steps[x]}, s0 - d0)>"
             f"(%o{x})[%{x}]" for x in order]
    a = "memref<?x?xi32>"
    c = "memref<?x?xi128>"
    view = "memref<?x?xi32, strided<[?, 1], offset: ?>>"
    out = "memref<?x?xi128, strided<[?, 1], offset: ?>>"
    model = f"""
func.func @named(%a: {a}, %b: {a}, %c: {c}) {{
  {' '.join(constants)}
  %one = arith.constant 1 : index
  %zero = arith.constant 0 : index
  %init = arith.constant 0 : i128
  %rows = memref.dim %c, %zero : {c}
  %cols = memref.dim %c, %one : {c}
  scf.for %i = %zero to %rows step %one {{
    scf.for %j = %zero to %cols step %one {{
      memref.store %init, %c[%i, %j] : {c}
    }}
  }}
  %m = memref.dim %a, %zero : {a}
  %k = memref.dim %a, %one : {a}
  %n = memref.dim %b, %one : {a}
  {' '.join(outer)}
    {' '.join(clips)}
    %x = memref.subview %a[%om, %ok] [%tm, %tk] [1, 1] : {a} to {view}
    %y = memref.subview %b[%ok, %on] [%tk, %tn] [1, 1] : {a} to {view}
    %z = memref.subview %c[%om, %on] [%tm, %tn] [1, 1] : {c} to {out}
    scf.for %u = %zero to %tm step %one {{
      scf.for %v = %zero to %tn step %one {{
        scf.for %w = %zero to %tk step %one {{
          %left = memref.load %x[%u, %w] : {view}
          %right = memref.load %y[%w, %v] : {view}
          %acc = memref.load %z[%u, %v] : {out}
          %lhs = arith.extsi %left : i32 to i128
          %rhs = arith.extsi %right : i32 to i128
          %product = arith.muli %lhs, %rhs : i128
          %sum = arith.addi %acc, %product : i128
          memref.store %sum, %z[%u, %v] : {out}
        }}
      }}
    }}
  }} }} }}
  return
}}
"""
    return kernel(run(["mlir-opt"], input=model.encode(), stdout=PIPE, check=True).stdout)


def kernel(loops):
    # This fixture uses affine maps only in @named. Include their definitions.
    maps, body = loops.decode().split("module {", 1)
    start = body.index("  func.func @named(")
    return (maps + body[start:body.index("\n  }", start) + 4]).splitlines()


def witness():
    a, b, n = pattern(5, 15, 7)
    # 0+1+2+3+4-2-5 = 0+1+0+1+0+1+0. Reusing B's first
    # column tile preserves every row sum, although five cells per row change.
    return a, [[row[0] - 7 * j for j in (0, 1, 2, 3, 4, -2, -5)] for row in b], n


def controls(loops, model, a, b, n, exact):
    # Only mutate the K-first dump, after establishing its precise structure.
    # All three changes keep loads in bounds for this witness.
    for name, old, new, left, right in [
        ("B origin", b"memref.subview %arg1[%arg3, %arg5]",
         b"memref.subview %arg1[%arg3, %c0]", a,
         [[row[j % 2] for j in range(n)] for row in b]),
        ("unsigned A", b"arith.extsi %3 : i32 to i128", b"arith.extui %3 : i32 to i128",
         [[x % 2**32 for x in row] for row in a], b),
        ("short K", b"(7, -d0 + s0)", b"(7, -d0 + s0 - 1)",
         [row[:-1] for row in a], b[:-1]),
    ]:
        if loops.count(old) != 1:
            raise AssertionError((name, "expected one mutation site"))
        changed = loops.replace(old, new)
        if kernel(changed) == model:
            raise AssertionError((name, "loop model missed change"))
        predicted = [sum(x * y for x, y in zip(row, col, strict=True))
                     for row in left for col in zip(*right, strict=True)]
        if predicted == exact:
            raise AssertionError((name, "ineffective control"))
        if name == "B origin":
            for start in range(0, len(exact), n):
                if sum(predicted[start:start + n]) != sum(exact[start:start + n]):
                    raise AssertionError("index control must preserve each row sum")
        compare(jit(changed), exact, predicted, (len(a), len(b), n))
        print(name, sum(x != y for x, y in zip(predicted, exact)), "cells differ",
              "checksum delta", sum(predicted) - sum(exact))


def main():
    with TemporaryDirectory() as tmp:
        exe = build_pilot(tmp)
        control_case = witness()
        inputs = [*cases(), pattern(5, 5, 5), control_case]
        answers = [reference(exe, *case) for case in inputs]
        template = (HERE / "tile.mlir").read_text()
        library = Path(tmp) / "schedule.mlir"
        for sizes, order, interchange in [
            ((2, 3, 4), "mnk", ""),
            ((4, 2, 7), "mnk", ""),
            ((4, 2, 7), "kmn", " interchange = [2, 0, 1]"),
        ]:
            library.write_text(template.replace("tile_sizes [2, 3, 4]",
                                                f"tile_sizes {list(sizes)}{interchange}"))
            model = expected_kernel(sizes, order)
            for case, exact in zip(inputs, answers, strict=True):
                loops = transform(module(*case, False), library)
                actual = kernel(loops)
                if actual != model:
                    raise AssertionError("\n".join(unified_diff(model, actual, "model", "JIT input")))
                a, b, n = case
                compare(jit(loops), exact, exact, (len(a), len(b), n))
                if order == "kmn" and case is control_case:
                    controls(loops, model, *case, exact)
            print(sizes, order, len(inputs), "loop dumps,", sum(map(len, answers)), "cell pairs")


if __name__ == "__main__":
    main()
