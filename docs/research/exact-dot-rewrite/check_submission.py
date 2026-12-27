"""Compare an earlier readback with @blocked at the start of lowering."""
import os
import sys
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory

from boundaries import replace_once
from check import BLOCKED, HERE, compare, oracle
from check_readback import EXPOSED, HIDDEN, readback


def main(reader, observer):
    # Only this standalone input has been checked so far. Edit its returned
    # specialization before it is embedded alongside @dot and the CPU harness.
    original = readback(reader, BLOCKED, len(HIDDEN[0]), "match")
    renamed = original.replace("%wide_y", "%rhs")
    changed = replace_once(original, "extsi %y", "extsi %x")
    identity = replace_once(original, "scf.yield %next",
                            "%id = arith.addi %next, %zero : i128\n"
                            "      scf.yield %id")
    if renamed == original:
        raise AssertionError("missing SSA rename")

    with TemporaryDirectory() as tmp:
        exe = Path(tmp) / "dot"
        run([os.environ.get("CXX", "g++"), "-std=c++17", "-O2",
             HERE.parents[2] / "dot.cpp", "-o", exe], check=True)
        for case, (a, b) in [("masked", HIDDEN), ("exposed", EXPOSED)]:
            exact = oracle(exe, a, b)
            squares = sum(x * x for x in a)
            if (squares == exact) != (case == "masked"):
                raise AssertionError("ineffective witness")
            for name, kernel, verdict, predicted in [
                ("unchanged", original, "match", exact),
                ("renamed", renamed, "match", exact),
                ("duplicate x", changed, "different edge: extensions", squares),
                ("add zero", identity, "unsupported: scf.yield", exact),
            ]:
                observed = compare(a, b, kernel, exact, predicted, observer=observer)
                if observed != verdict + "\n":
                    raise AssertionError((case, name, verdict, observed))
                print(f"{case}, {name}: match -> {verdict}, "
                      f"serial/exact {exact}, blocked {predicted}")


if __name__ == "__main__":
    main(*sys.argv[1:])
