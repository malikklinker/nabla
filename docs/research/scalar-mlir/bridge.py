"""Translate only the single-block i64 text printed by compiler/ir_print.nbl."""
import re
import sys


class Malformed(ValueError):
    pass


class Unsupported(ValueError):
    pass


NAME = r"[A-Za-z_][A-Za-z_0-9]*"
HEADER = re.compile(rf"fn @({NAME})\((.*)\) -> i64 {{")
PARAM = re.compile(rf"(%{NAME}): i64")
STEP = re.compile(r"  %([0-9]+) = ([a-z]+)\.i64 (.+)")
PREDICATES = {"eq": "eq", "ne": "ne", "lt": "slt", "le": "sle", "gt": "sgt", "ge": "sge"}


def instruction(out, dest, op, args, values, zero):
    if op == "const":
        if not re.fullmatch(r"0|-?[1-9][0-9]{0,18}", args) or not -2**63 <= int(args) < 2**63:
            raise Malformed(f"invalid i64 constant {args!r}")
        out.append(f"  {dest} = arith.constant {args} : i64")
        return

    if op not in PREDICATES and op not in ("add", "sub", "mul", "not", "and", "or"):
        raise Unsupported(f"unknown scalar opcode {op!r}")
    operands = args.split(", ")
    if len(operands) != (1 if op == "not" else 2) or any(a not in values for a in operands):
        raise Malformed(f"invalid {op} operands {args!r}")
    lhs = values[operands[0]]
    rhs = values[operands[-1]]
    if op in ("add", "sub", "mul"):
        out.append(f"  {dest} = arith.{op}i {lhs}, {rhs} : i64")
        return

    bit = f"{dest}_bit"
    if op in PREDICATES:
        out.append(f"  {bit} = arith.cmpi {PREDICATES[op]}, {lhs}, {rhs} : i64")
    else:
        if zero is None:
            zero = f"{dest}_zero"
            out.append(f"  {zero} = arith.constant 0 : i64")
        if op == "not":
            out.append(f"  {bit} = arith.cmpi eq, {lhs}, {zero} : i64")
        else:
            out.append(f"  {dest}_l = arith.cmpi ne, {lhs}, {zero} : i64")
            out.append(f"  {dest}_r = arith.cmpi ne, {rhs}, {zero} : i64")
            out.append(f"  {bit} = arith.{op}i {dest}_l, {dest}_r : i1")
    out.append(f"  {dest} = arith.extui {bit} : i1 to i64")


def translate(text, *, direct=False):
    """For direct correspondence, match only the symbol and zero-helper conventions."""
    lines = iter(text.splitlines())
    out = []
    names = set()
    for header in lines:
        match = HEADER.fullmatch(header)
        if not match or match[1] in names:
            raise Malformed(f"invalid or duplicate function {header!r}")
        name, params = match.groups()
        names.add(name)
        values = {}
        for param in params.split(", ") if params else ():
            arg = PARAM.fullmatch(param)
            if not arg or arg[1] in values:
                raise Malformed(f"invalid or duplicate parameter {param!r}")
            values[arg[1]] = f"%a{len(values)}"
        signature = ", ".join(f"{a}: i64" for a in values.values())
        symbol = f"nabla_{name}" if direct else name
        out.append(f"func.func @{symbol}({signature}) -> i64 {{")
        zero = "%shared" if direct else None
        if direct:
            out.append(f"  {zero} = arith.constant 0 : i64")
        for i, line in enumerate(lines):
            if line.startswith("  ret "):
                result = line[6:]
                if result not in values or next(lines, None) != "}":
                    raise Malformed(f"invalid or non-final return in {name}")
                out.extend([f"  func.return {values[result]} : i64", "}"])
                break
            step = STEP.fullmatch(line)
            if not step or step[1] != str(i):
                raise Malformed(f"expected instruction %{i} or return, got {line!r}")
            dest = f"%v{i}"
            instruction(out, dest, step[2], step[3], values, zero)
            values[f"%{i}"] = dest
        else:
            raise Malformed(f"missing return in {name}")
    if not names:
        raise Unsupported("no functions to translate")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    try:
        sys.stdout.write(translate(sys.stdin.read()))
    except (Malformed, Unsupported) as error:
        sys.exit(f"{type(error).__name__}: {error}")
