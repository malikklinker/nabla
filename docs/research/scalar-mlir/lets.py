"""Compare generated immutable locals against source values and stock MLIR."""
from itertools import permutations
from pathlib import Path
import random
import subprocess
from tempfile import TemporaryDirectory

from trees import If, Let, OPS, check, jit_module, leaves, readback, select, values, wrap


PARAMS = ("x", "y", "z")
BIG = 2**32


def corpus():
    # Two distinct definitions of x-y and a zero-instruction alias.
    control = Let((("left", ("-", "x", "y")), ("right", ("-", "y", "x")),
                   ("same", ("-", "x", "y")), ("alias", "left")),
                  If("z", Let((("put", ("-", "alias", "right")),),
                              ("return", ("-", "put", "same"))),
                     Let((("put", ("-", "right", "same")),), ("return", "put"))))
    yield "control", PARAMS, control, [dict(x=BIG, y=0, z=z) for z in (0, 2)]

    rng = random.Random(88)
    inputs = [dict(x=x, y=y, z=z) for x, y in zip(values, reversed(values)) for z in (0, BIG)]
    inputs.extend({key: wrap(rng.getrandbits(64)) for key in PARAMS} for _ in range(4))
    for i, op in enumerate(OPS):
        expr = (op, "delta") if op == "!" else (op, "delta", ("+", "y", i))
        bindings = (("arg", "x"), ("delta", ("-", "arg", "y")), ("value", expr),
                    ("copy", "value"))
        # Alternate straight-line and nested uses. Siblings reuse the name
        # of an intrinsic. A nested leaf reads both local and ancestor values.
        if i % 2:
            yes = Let((("put", ("*", "copy", "delta")), ("flag", ("<", "arg", "y"))),
                      If("flag", Let((("result", ("-", "put", "copy")),), ("return", "result")),
                         ("return", ("+", "put", "arg"))))
            no = Let((("put", ("-", "delta", "copy")),), ("return", "put"))
            tree = Let(bindings + (("condition", "z"),), If("condition", yes, no))
        else:
            tree = Let(bindings, ("return", ("-", "copy", ("*", "delta", "z"))))
        if len({id(select(tree, env)[0]) for env in inputs}) != leaves(tree):
            raise SystemExit("unexercised generated leaf")
        for j, params in enumerate(permutations(PARAMS)):
            yield f"locals{i}_{j}", params, tree, inputs


def controls(functions, expected, library, rows):
    control, rest = functions.split("}\n", 1)
    a = "%v0 = arith.subi %arg_x, %arg_y : i64"
    b = "%v1 = arith.subi %arg_y, %arg_x : i64"
    edits = [
        # Exchange initializers, operands of a later use, or the return.
        (a + "\n  " + b, b.replace("%v1", "%v0") + "\n  " + a.replace("%v0", "%v1"), -3 * BIG),
        ("subi %v0, %v1", "subi %v1, %v0", -3 * BIG),
        ("func.return %v4 ", "func.return %v3 ", 2 * BIG),
        # Wrong definition order and wrong identity both preserve the result.
        (a + "\n  " + b, b + "\n  " + a, BIG),
        ("subi %v3, %v2", "subi %v3, %v0", BIG),
    ]
    args = (BIG, 0, 2)
    assert ("control", *args, BIG) in rows
    for old, new, result in edits:
        if control.count(old) != 1:
            raise SystemExit(f"expected one control site for {old}")
        edited = control.replace(old, new) + "}\n"
        if readback(edited + rest) == expected:
            raise SystemExit(f"missed {new}")
        actual = jit_module(edited, [("nabla_control", *args)], library)
        if actual != f"{result}\n":
            raise SystemExit(f"{new}: expected {result}, got {actual!r}")
    # Name reuse in the sibling does not make the first put dominate it.
    bad = control.replace("func.return %v5 ", "func.return %v3 ") + "}\n"
    failed = subprocess.run(["mlir-opt"], input=bad, text=True, capture_output=True)
    if not failed.returncode or "does not dominate" not in failed.stderr:
        raise SystemExit("expected stock dominance rejection")
    print("Detected five verifying edits (two equal results) and a non-dominating sibling use")


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        check(Path(directory), corpus, controls)
