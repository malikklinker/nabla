"""Exercise the optional readback binary before CPU replay of each control."""

from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from check import HERE, INPUTS, FUNCTIONS, build, expect, run


BASE = (HERE / "branches.mlir").read_text()
AND = "cf.cond_br %p, ^rhs, ^done(%p : i1)"
WRITE = "%r = func.call @n_put(%a) : (i64) -> i64"
FIRST = "%left = func.call @both(%x) : (i64) -> i64"
SECOND = "%result = func.call @either(%left) : (i64) -> i64"


def change(old, new, text=BASE):
    if old not in text:
        raise SystemExit(f"missing mutation site: {old}")
    return text.replace(old, new, 1)


def controls():
    # label, module text, entry, expected status, (writes, result) by path
    yield "AND", BASE, "both", 0, ("", 0), ("A", 0)
    yield "OR", BASE, "either", 0, ("B", 0), ("", 1)
    yield "ordered", BASE, "sequence", 0, ("B", 0), ("AB", 0)
    yield "eager", BASE, "eager", 1, ("A", 0), ("A", 0)

    swapped = change(AND, "%false = arith.constant false\n"
                     "    cf.cond_br %p, ^done(%false : i1), ^rhs")
    yield "swapped", swapped, "both", 1, ("A", 0), ("", 0)
    inverted = change("cmpi ne", "cmpi eq", swapped)
    yield "inverted", inverted, "both", 0, ("", 0), ("A", 0)
    wrong = change("cf.br ^done(%q", "cf.br ^done(%p")
    yield "join", wrong, "both", 1, ("", 0), ("A", 1)
    silent = change(WRITE, "%r = arith.constant 0 : i64")
    yield "omitted", silent, "both", 1, ("", 0), ("", 0)
    wrong_return = change("arith.extui %v : i1 to i64", "arith.constant 256 : i64")
    yield "result", wrong_return, "both", 1, ("", 256), ("A", 256)
    yield "byte", change("constant 66", "constant 65"), "either", 1, ("A", 0), ("", 1)
    stale = change("@either(%left)", "@either(%x)")
    yield "input", stale, "sequence", 1, ("B", 0), ("A", 1)
    twice = change(FIRST, FIRST + "\n    " + FIRST.replace("%left", "%extra"))
    yield "repeated", twice, "sequence", 1, ("B", 0), ("AAB", 0)
    reversed_calls = change(FIRST + "\n    " + SECOND, """%zero = arith.constant 0 : i64
    %first = func.call @either(%zero) : (i64) -> i64
    %result = func.call @both(%x) : (i64) -> i64""")
    yield "reversed", reversed_calls, "sequence", 1, ("B", 0), ("BA", 0)


def check(tmp, validator):
    module = tmp / "candidate.mlir"
    for label, text, entry, status, zero, nonzero in controls():
        module.write_text(text)
        run("mlir-opt", module)
        source = "both" if entry == "eager" else entry
        verdict = subprocess.run([validator, module, source, entry],
                                 text=True, stdout=subprocess.PIPE)
        expect(label, verdict.returncode, status)
        report = (f'zero "{zero[0]}" {zero[1]}\n'
                  f'nonzero "{nonzero[0]}" {nonzero[1]}\n'
                  + ("match\n" if status == 0 else "mismatch\n"))
        expect(label, verdict.stdout, report)

        # Execute even the mismatches, deliberately, to test the readback.
        exe = build(tmp, module)
        index = (*FUNCTIONS, "eager").index(entry)
        for x in INPUTS:
            output = run(exe, data=f"{x}\n".encode()).splitlines(keepends=True)
            writes, result = nonzero if x else zero
            expect(f"{label}({x})", output[index], f"{writes}{result}\n".encode())
        summary = ", ".join(report.splitlines())
        print(f"{label}: {summary} (CPU x {len(INPUTS)})")

    # Separate type errors and scope limits from behavioral mismatches.
    module.write_text(change("done(%p : i1)", "done(%zero : i64)"))
    invalid = subprocess.run(["mlir-opt", module], capture_output=True)
    expect("invalid edge", invalid.returncode, 1)
    expect("type diagnostic", b"type mismatch" in invalid.stderr, True)
    args = [validator, module, "both", "both"]
    expect("invalid", subprocess.run(args, capture_output=True).returncode, 2)
    # Both predicates agree at 0 and 1. Only one agrees at -7.
    for predicate, negative in (("sgt, %x, %zero", b"0"), ("ne, %zero, %x", b"A0")):
        module.write_text(change("ne, %x, %zero", predicate))
        run("mlir-opt", module)
        outside = subprocess.run(args, capture_output=True)
        expect("unsupported", outside.returncode, 2)
        expect("scope diagnostic", b"outside experiment" in outside.stderr, True)
        exe = build(tmp, module)
        for x, line in ((0, b"0"), (1, b"A0"), (-7, negative)):
            expect(predicate, run(exe, data=f"{x}\n".encode()).splitlines()[0], line)
    print("Invalid edge and two unsupported comparisons declined")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python3 -B check_direct.py PATH_TO_VALIDATOR")
    with TemporaryDirectory() as directory:
        check(Path(directory), Path(sys.argv[1]).resolve())
