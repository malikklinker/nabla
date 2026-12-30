"""Lower a bounded, typed statement capture to stock cf. Run from repo root."""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from word_buffer import check_buffer
from capture import ARITHMETIC, PREDICATES, Branch, Loop, capture, prepare_probe


def lower(fn, order=None, inner_order=None, join_order=None, *, words=False):
    args = ("%a", "%b")
    buffers = {}
    if words:
        check_buffer(fn)
        args = tuple(f"%{c}" for c in "abcdefgh"[:len(fn.params) - 1]) + ("%n",)
    params = ", ".join(f"{arg}: i64" for arg in args)
    lines = [f"func.func @{fn.name}({params}) -> i64 {{"]
    env = dict(zip(fn.params, args, strict=True))

    def emit(op):
        value = f"%v{len(lines)}"
        lines.append(f"  {value} = {op}")
        return value

    def expr(node):
        if node.op == "read":
            return env[node.value]
        if node.op == "literal":
            return emit(f"arith.constant {node.value} : i64")
        if words and node.op == "load64":
            # check_buffer established exact scaling and bounds. Lower the
            # actual unscaled expression against the dominating allocation.
            index = expr(node.children[1].children[0])
            slot = emit(f"arith.index_cast {index} : i64 to index")
            base = buffers[node.children[0].value]
            return emit(f"memref.load {base}[{slot}] : memref<4xi64>")
        lhs, rhs = map(expr, node.children)
        if node.op in ARITHMETIC:
            return emit(f"arith.{ARITHMETIC[node.op]} {lhs}, {rhs} : i64")
        pred = emit(f"arith.cmpi {PREDICATES[node.op]}, {lhs}, {rhs} : i64")
        return emit(f"arith.extui {pred} : i1 to i64")

    def block(statements):
        for statement in statements:
            if isinstance(statement, Loop):
                loop(statement, "inner_", inner_order)
            elif isinstance(statement, Branch):
                diamond(statement)
            elif words and statement.rhs.op == "bytes_new":
                base = "%buffer" if not buffers else "%buffer2"
                buffers[statement.target] = base
                lines.append(f"  {base} = memref.alloca() : memref<4xi64>")
            elif words and statement.kind == "discard":
                handle, offset, value = statement.rhs.children
                base = buffers[handle.value]
                slot = emit(f"arith.constant {offset.value // 8} : index")
                lines.append(f"  memref.store {expr(value)}, {base}[{slot}] : memref<4xi64>")
            else:
                # Each write takes effect before the next expression.
                env[statement.target] = expr(statement.rhs)

    def condition(node):
        flag = expr(node.test)
        zero = emit("arith.constant 0 : i64")
        return emit(f"arith.cmpi ne, {flag}, {zero} : i64")

    def layout(permutation):
        bindings = list(env)
        if permutation is None:
            return bindings
        if sorted(permutation) != list(range(len(bindings))):
            raise ValueError("expected permutation of state slots")
        return [bindings[i] for i in permutation]

    def transfer(label, bindings):
        values = ", ".join(env[key] for key in bindings)
        types = ", ".join(["i64"] * len(bindings))
        lines.append(f"  cf.br ^{label}({values} : {types})")

    def enter(label, prefix, bindings, live):
        slots = {key: f"%{prefix}{i}" for i, key in enumerate(bindings)}
        args = ", ".join(f"{v}: i64" for v in slots.values())
        lines.append(f"^{label}({args}):")
        return {key: slots[key] for key in live}

    def diamond(node):
        nonlocal env
        incoming = env
        bindings = layout(join_order)
        lines.append(f"  cf.cond_br {condition(node)}, ^yes, ^no")
        for label, body in (("yes", node.yes), ("no", node.no or ())):
            lines.append(f"^{label}:")
            env = incoming.copy()
            block(body)
            transfer("join", bindings)
        env = enter("join", "j", bindings, incoming)

    def loop(node, prefix, permutation):
        nonlocal env
        bindings = layout(permutation)
        label = prefix + "header"
        transfer(label, bindings)
        header = enter(label, prefix + "h", bindings, env)
        env = header.copy()
        test = condition(node)
        lines.extend([f"  cf.cond_br {test}, ^{prefix}body, ^{prefix}done", f"^{prefix}body:"])
        block(node.body)
        transfer(label, bindings)
        lines.append(f"^{prefix}done:")
        # On exit use the last tested values, even on zero trips. Only
        # declarations live on entry survive into the enclosing block.
        env = header

    block(fn.before)
    loop(fn.loop, "", order)
    block(fn.after)
    result = expr(fn.result)
    lines.extend([f"  func.return {result} : i64", "}"])
    return "\n".join(lines) + "\n"


def translate(probe, source, *, words=False):
    functions = capture(probe, source, words=words)
    return "".join(lower(fn, words=words) for fn in functions).encode()


def main():
    words = sys.argv[1:] == ["--words"]
    if sys.argv[1:] and not words:
        raise SystemExit("usage: statements.py [--words]")
    with TemporaryDirectory() as directory:
        tmp = Path(directory)
        prepare_probe(tmp, words=words)
        probe = tmp / "probe"
        subprocess.run(["./nabla", "build", tmp / "probe.nbl", "-o", probe], check=True)
        return translate(probe, sys.stdin.buffer.read(), words=words)


if __name__ == "__main__":
    try:
        sys.stdout.buffer.write(main())
    except (ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"statement experiment rejected input: {error}")
