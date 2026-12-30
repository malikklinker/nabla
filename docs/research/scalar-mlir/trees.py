"""Generate pure source trees, independent MLIR references and signed witnesses."""
from dataclasses import dataclass
from itertools import product
import operator
import os
from pathlib import Path
import random
import subprocess
from tempfile import TemporaryDirectory

from check import HERE, check_rows, jit_module, readback, run, wrap
from bridge import instruction
from corpus import literal, values


@dataclass
class If:
    condition: object
    yes: object
    no: object


@dataclass
class Let:
    bindings: tuple
    body: object


# Source expressions are names, integers or (operator, *operands). Parameter
# names stay fixed while their positions change. No compiler output is input.
NAMES = ("put", "v0", "test")
OPS = {
    "+": ("add", operator.add), "-": ("sub", operator.sub), "*": ("mul", operator.mul),
    "<": ("lt", operator.lt), "<=": ("le", operator.le), "==": ("eq", operator.eq),
    ">": ("gt", operator.gt), ">=": ("ge", operator.ge), "!=": ("ne", operator.ne),
    "!": ("not", operator.not_), "&&": ("and", None), "||": ("or", None),
}


def evaluate(expr, env):
    if isinstance(expr, str):
        return env[expr]
    if isinstance(expr, int):
        return expr
    op, *args = expr
    left = evaluate(args[0], env)
    if op == "&&":
        return int(bool(left) and bool(evaluate(args[1], env)))
    if op == "||":
        return int(bool(left) or bool(evaluate(args[1], env)))
    return wrap(OPS[op][1](left, *(evaluate(arg, env) for arg in args[1:])))


def select(tree, env):
    env = env.copy()
    while isinstance(tree, (If, Let)):
        if isinstance(tree, Let):
            for key, value in tree.bindings:
                env[key] = evaluate(value, env)
            tree = tree.body
        else:
            tree = tree.yes if evaluate(tree.condition, env) else tree.no
    return tree, env


def source(node):
    if isinstance(node, Let):
        prefix = "".join(f"let {k} = {source(v)}; " for k, v in node.bindings)
        return prefix + source(node.body)
    if isinstance(node, If):
        return f"if ({source(node.condition)}) {{ {source(node.yes)} }} else {{ {source(node.no)} }}"
    if isinstance(node, tuple):
        op, *args = node
        if op == "return":
            return f"return {source(args[0])};"
        if op == "!":
            return f"(!{source(args[0])})"
        return f"({source(args[0])} {op} {source(args[1])})"
    return "Minimum" if node == -2**63 else str(node)


def reference(name, params, tree):
    # Use path names for blocks and definitions, and positional arguments.
    # Each subtree inherits just its ancestors' bindings. Reuse the
    # independent text bridge for individual ops.
    arguments = {key: f"%a{i}" for i, key in enumerate(params)}
    signature = ", ".join(f"{arg}: i64" for arg in arguments.values())
    out = [f"func.func @nabla_{name}({signature}) -> i64 {{", "%z = arith.constant 0 : i64"]

    def expression(expr, path, scope):
        if isinstance(expr, str):
            return scope[expr]
        dest = "%" + path
        if isinstance(expr, int):
            instruction(out, dest, "const", str(expr), {}, "%z")
        else:
            op, *args = expr
            uses = [expression(arg, path + str(i), scope) for i, arg in enumerate(args)]
            instruction(out, dest, OPS[op][0], ", ".join(uses), {u: u for u in uses}, "%z")
        return dest

    def block(node, path, scope):
        if isinstance(node, Let):
            local = scope.copy()
            for index, (key, value) in enumerate(node.bindings):
                local[key] = expression(value, f"{path}L{index}_", local)
            block(node.body, path + "B", local)
        elif isinstance(node, If):
            value = expression(node.condition, path, scope)
            out.append(f"%p{path} = arith.cmpi ne, {value}, %z : i64")
            out.append(f"cf.cond_br %p{path}, ^{path}T, ^{path}F")
            for letter, child in [("T", node.yes), ("F", node.no)]:
                out.append(f"^{path}{letter}:")
                block(child, path + letter, scope)
        else:
            out.append(f"func.return {expression(node[1], path, scope)} : i64")

    block(tree, "b", arguments)
    return "\n".join(out + ["}"])


def generate(rng, inputs, depth, shape):
    def expr(level):
        if not level or rng.randrange(4) == 0:
            if rng.randrange(3):
                return rng.choice(NAMES)
            return rng.choice([0, 1, 2**32, -2**63, 2**63 - 1, rng.getrandbits(63)])
        op = rng.choice(list(OPS))
        return (op, *(expr(level - 1) for _ in range(1 if op == "!" else 2)))

    # Split actual full-width inputs so every generated leaf gets a witness.
    if depth and len(inputs) > 1:
        for _ in range(32):
            cond = expr(3)
            yes, no = [], []
            for env in inputs:
                (yes if evaluate(cond, env) else no).append(env)
            if yes and no:
                return If(cond, generate(rng, yes, 0 if shape == "right" else depth - 1, shape),
                          generate(rng, no, 0 if shape == "left" else depth - 1, shape))
    return ("return", expr(4))


def leaves(tree):
    if isinstance(tree, Let):
        return leaves(tree.body)
    return leaves(tree.yes) + leaves(tree.no) if isinstance(tree, If) else 1


def corpus():
    rng = random.Random(861)
    inputs = [dict(zip(NAMES, row)) for row in product(values, repeat=3)]
    inputs.extend(dict(zip(NAMES, (wrap(rng.getrandbits(64)) for _ in NAMES))) for _ in range(64))
    # A small, stable target for individual, verifying edits below.
    control = If(("+", "put", 0),
                 If(("-", "v0", "test"), ("return", ("+", "v0", 0)),
                    ("return", ("-", "test", "v0"))), ("return", "test"))
    witnesses = [(2, 2**32, 2**32), (2, 2**32, 2**33), (0, 1, 2)]
    yield "control", NAMES, control, [dict(zip(NAMES, row)) for row in witnesses]
    for i in range(18):
        tree = generate(rng, inputs, 2 + i // 3, ("left", "right", "both")[i % 3])
        witnesses = {}
        for env in inputs:
            node, _ = select(tree, env)
            witnesses.setdefault(id(node), env)
        if len(witnesses) != leaves(tree):
            raise SystemExit("unexercised generated leaf")
        rows = list(witnesses.values()) + rng.sample(inputs, 8)
        yield f"tree{i}", NAMES, tree, rows
        yield f"permuted{i}", NAMES[1:] + NAMES[:1], tree, rows


def controls(functions, expected, library, rows):
    big = 2**32
    edits = [
        ("^yes1, ^no1", "^no1, ^yes1", (2, big, big), big, True),
        ("cmpi ne, %v2,", "cmpi ne, %v1,", (2, big, big), big, True),
        ("func.return %v4 ", "func.return %v2 ", (2, big, 2 * big), -big, True),
        ("addi %arg_v0, %v3", "addi %arg_test, %v3", (2, big, 2 * big), 2 * big, True),
        # Equal-valued zero from the ancestor. JIT results cannot detect it.
        ("addi %arg_v0, %v3", "addi %arg_v0, %v0", (2, big, 2 * big), big, False),
    ]
    original = {tuple(args): value for name, *args, value in rows if name == "control"}
    control, rest = functions.split("}\n", 1)
    for old, new, args, result, changes_value in edits:
        if control.count(old) != 1:
            raise SystemExit(f"expected one control site for {old}")
        edited = control.replace(old, new) + "}\n" + rest
        if readback(edited) == expected:
            raise SystemExit(f"missed {new}")
        actual = jit_module(edited, [("nabla_control", *args)], library)
        if actual != f"{result}\n" or (result != original[args]) != changes_value:
            raise SystemExit(f"{new}: expected {result}, got {actual!r}")
    # A value from the sibling arm does not dominate this use.
    bad = control.replace("func.return %v5 ", "func.return %v4 ") + "}\n"
    failed = subprocess.run(["mlir-opt"], input=bad, text=True, capture_output=True)
    if not failed.returncode or "does not dominate" not in failed.stderr:
        raise SystemExit("expected stock dominance rejection")
    print("Detected five verifying edits and a non-dominating sibling use")


def check(work, generate_cases=corpus, check_controls=controls):
    sources, references, rows = [], [], []
    for name, params, tree, inputs in generate_cases():
        signature = ", ".join(f"{p}: i64" for p in params)
        sources.append(f"fn {name}({signature}) -> i64 {{ {source(tree)} }}")
        references.append(reference(name, params, tree))
        for env in inputs:
            node, local = select(tree, env)
            rows.append((name, *(env[p] for p in params), evaluate(node[1], local)))
    (work / "corpus.nbl").write_text("const Minimum = comptime(9223372036854775807 + 1);")
    unit = work / "trees.nbl"
    unit.write_text("use corpus;\n" + "\n".join(sources))
    native = work / "native.nbl"
    body = [f"decimal({name}({', '.join(map(literal, args))})); put(10);" for name, *args, _ in rows]
    native.write_text("use trees;\nfn main() -> i64 {\n" + "\n".join(body) + "\nreturn 0; }")
    library = work / "report.so"
    run(os.environ.get("CC", "cc"), "-shared", "-fPIC", HERE / "report.c", "-o", library)
    run("bash", HERE / "first.sh", work)
    ordinary = subprocess.run(["./nabla", "emit-ir", unit], capture_output=True)
    if ordinary.returncode != 1 or ordinary.stdout or b"E120" not in ordinary.stderr:
        raise SystemExit("expected E120 and empty stdout for scalar IR")
    first = run("tools/emit-mlir", work / "mlir", unit)
    second = run("tools/emit-mlir", unit)
    if first != second:
        raise SystemExit("MLIR differs between generations")
    expected = readback("\n".join(references))
    calls = [("nabla_" + name, *args) for name, *args, _ in rows]
    for generation, functions, output in [
        ("first", first, (work / "first.out").read_text()),
        ("second", second, run("./nabla", "run", native)),
    ]:
        if readback(functions) != expected:
            raise SystemExit(f"{generation} tree readback mismatch")
        check_rows("native", output, rows)
        check_rows("JIT", jit_module(functions, calls, library), rows)
        print(f"{generation}: {len(sources)} functions, {len(rows)} native, Python and CPU JIT results matched")
    check_controls(second, expected, library, rows)


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        check(Path(directory))
