"""Lower a bounded, typed statement capture to stock cf. Run from repo root."""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from capture import ARITHMETIC, PREDICATES, capture, prepare_probe


def lower(fn, order=None):
    lines = [f"func.func @{fn.name}(%a: i64, %b: i64) -> i64 {{"]
    env = dict(zip(fn.params, ("%a", "%b"), strict=True))

    def emit(op):
        value = f"%v{len(lines)}"
        lines.append(f"  {value} = {op}")
        return value

    def expr(node):
        if node.op == "read":
            return env[node.value]
        if node.op == "literal":
            return emit(f"arith.constant {node.value} : i64")
        lhs, rhs = map(expr, node.children)
        if node.op in ARITHMETIC:
            return emit(f"arith.{ARITHMETIC[node.op]} {lhs}, {rhs} : i64")
        pred = emit(f"arith.cmpi {PREDICATES[node.op]}, {lhs}, {rhs} : i64")
        return emit(f"arith.extui {pred} : i1 to i64")

    def straight(statements):
        for statement in statements:
            # Evaluate against the current version, then publish to the
            # next statement, even for another write to the same binding.
            env[statement.target] = expr(statement.rhs)

    straight(fn.before)
    # Carry the full pre-loop environment. The harness may permute slots.
    bindings = list(env)
    if order is not None:
        if sorted(order) != list(range(len(bindings))):
            raise ValueError("expected permutation of header slots")
        bindings = [bindings[i] for i in order]

    def branch():
        values = ", ".join(env[key] for key in bindings)
        types = ", ".join(["i64"] * len(bindings))
        lines.append(f"  cf.br ^header({values} : {types})")

    branch()
    header = {key: f"%h{i}" for i, key in enumerate(bindings)}
    env = header.copy()
    lines.append("^header(" + ", ".join(f"{v}: i64" for v in env.values()) + "):")
    flag = expr(fn.test)
    zero = emit("arith.constant 0 : i64")
    test = emit(f"arith.cmpi ne, {flag}, {zero} : i64")
    lines.extend([f"  cf.cond_br {test}, ^body, ^done", "^body:"])
    straight(fn.body)
    branch()
    lines.append("^done:")
    env = header
    straight(fn.after)
    result = expr(fn.result)
    lines.extend([f"  func.return {result} : i64", "}"])
    return "\n".join(lines) + "\n"


def translate(probe, source):
    return "".join(map(lower, capture(probe, source))).encode()


def main():
    with TemporaryDirectory() as directory:
        tmp = Path(directory)
        prepare_probe(tmp)
        probe = tmp / "probe"
        subprocess.run(["./nabla", "build", tmp / "probe.nbl", "-o", probe], check=True)
        return translate(probe, sys.stdin.buffer.read())


if __name__ == "__main__":
    try:
        sys.stdout.buffer.write(main())
    except (ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"statement experiment rejected input: {error}")
