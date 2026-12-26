"""Execute scalar instructions independently and compare with compiled Nabla."""
import itertools
import operator
from pathlib import Path
import json
import os
import subprocess
import sys


def wrap(x):
    return (int(x) + (1 << 63)) % (1 << 64) - (1 << 63)


OPS = {
    "add": operator.add, "sub": operator.sub, "mul": operator.mul,
    "eq": operator.eq, "ne": operator.ne, "lt": operator.lt,
    "le": operator.le, "gt": operator.gt, "ge": operator.ge,
    "and": lambda x, y: bool(x and y), "or": lambda x, y: bool(x or y),
    "not": operator.not_,
}


def interpret(body, x, y):
    values = {"%x": x, "%y": y}
    for i, line in enumerate(body[:-1]):
        dest, instruction = line.strip().split(" = ")
        assert dest == "%" + str(i), line
        op, operands = instruction.split(".i64 ")
        if op == "const":
            value = int(operands)
            assert value == wrap(value)
        else:
            value = OPS[op](*(values[arg] for arg in operands.split(", ")))
        values[dest] = wrap(value)
    assert body[-1].startswith("  ret ")
    return values[body[-1].split()[1]]


def literal(n):
    return str(n) if n >= 0 else "(0 - %d - 1)" % (-n - 1)


expressions = ["x", "!x", "x + y * (x - 2)", "(x * y) - x",
               "x < y || x == 0 && !y", "comptime(9223372036854775807 + 1)"]
expressions.extend("x %s y" % op for op in "+ - * == != < <= > >= && ||".split())
values = [-2**63, -2**32, -1, 0, 1, 2, 2**32, 2**63 - 1]
pairs = list(itertools.product(values, repeat=2))
source = "".join("fn op%d(x: i64, y: i64) -> i64 := %s;\n" % item
                 for item in enumerate(expressions))
ir = subprocess.check_output([sys.argv[1]], input=source.encode()).decode()
native = [source, "fn main() -> i64 {"]
expected = []
functions = ir.rstrip().split("\n}\n")
assert len(functions) == len(expressions)
for index, function in enumerate(functions):
    lines = function.rstrip("}").splitlines()
    assert lines[0] == "fn @op%d(%%x: i64, %%y: i64) -> i64 {" % index
    for x, y in pairs:
        expected.append(str(interpret(lines[1:], x, y)))
        native.append("decimal(op%d(%s, %s)); put(10);" % (index, literal(x), literal(y)))

# Check the same snapshot before and after overwriting every builder slot.
if len(sys.argv) > 3:
    header = "fn probe(x: i64, y: i64) -> i64 := "
    probes = ("x", "y", "65", "!y", "x - y", "x * y - 1", "x < y || !x", "(y - x) * x + y")
    for i, expr in enumerate(probes):
        fixture = (header + expr + ";").encode()
        original = subprocess.check_output([sys.argv[1]], input=fixture)
        printed = subprocess.check_output([sys.argv[3]], input=fixture)
        assert printed == original * 2, (expr, original, printed)
        frozen = printed[len(original):].decode().splitlines()[1:-1]
        native.insert(0, fixture.decode().replace("probe", f"probe{i}"))
        for x, y in pairs:
            expected.append(str(interpret(frozen, x, y)))
            native.append(f"decimal(probe{i}({literal(x)}, {literal(y)})); put(10);")
    overflow = subprocess.run([sys.argv[3]], input=(header + "x + y * (x - 2);").encode(),
                              stdout=subprocess.PIPE)
    assert overflow.returncode == 2 and not overflow.stdout, overflow

native.append("return 0; }")
work = Path(sys.argv[2])
(work / "ir-native.nbl").write_text("\n".join(native))
(work / "ir.expected").write_text("\n".join(expected) + "\n")
for bad, reason in [
    ("fn main() -> i64 := 0 && put(65);", "pure i64 expression"),
    ("fn main() -> i64 { return 0; }", "expression body"),
    ("fn id<T>(x: T) -> T := x;", "concrete function"),
    ("type Pair { a: i64 }", "constants and functions"),
    ("fn main() -> i64 := nope;", "unknown name"),
]:
    result = subprocess.run([sys.argv[1]], input=bad.encode(),
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert result.returncode == 1 and reason.encode() in result.stderr, result.stderr


# Check both skipped and taken calls. Even a fully lowered left operand
# must stay unpublished when a nested right operand fails.
for expression in ("0 && put(65)", "1 || put(65)", "1 && put(65)", "0 || put(65)",
                   "(1 + 2) && (0 || put(65))"):
    bad = f"fn skipped() -> i64 := {expression};".encode()
    failure = subprocess.run([sys.argv[1]], input=bad, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, env=dict(os.environ, NABLA_DIAGNOSTICS="1"))
    diagnostic = json.loads(failure.stderr)
    assert failure.returncode == 1 and diagnostic["code"] == "E120", diagnostic
    assert bad[diagnostic["start"]:diagnostic["end"]] == b"put(65)", diagnostic
    assert failure.stdout == b"", failure.stdout


# Reuse the instruction buffer across large bodies, a bare parameter and
# another definition. Balanced trees stay below the parser's depth limit.
wide = "1"
for _ in range(11):
    wide = "(" + wide + " + " + wide + ")"
batch = ("fn wide() -> i64 := " + wide + ";\n"
         "fn identity(x: i64) -> i64 := x;\n"
         "fn last() -> i64 := 9;\n")
blocks = subprocess.check_output([sys.argv[1]], input=batch.encode()).decode().split("}\n")
assert len(blocks) == 4
assert interpret(blocks[0].splitlines()[1:], 0, 0) == 2048
assert blocks[1].splitlines()[1:] == ["  ret %x"]
assert blocks[2].splitlines()[1:] == ["  %0 = const.i64 9", "  ret %0"]
