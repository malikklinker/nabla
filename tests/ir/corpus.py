"""Shared source and inputs for the scalar IR differential checks."""
import itertools


def literal(n):
    return str(n) if n >= 0 else "(0 - %d - 1)" % (-n - 1)


expressions = ["x", "!x", "x + y * (x - 2)", "(x * y) - x",
               "x < y || x == 0 && !y", "comptime(9223372036854775807 + 1)"]
expressions.extend("x %s y" % op for op in "+ - * == != < <= > >= && ||".split())
values = [-2**63, -2**32, -1, 0, 1, 2, 2**32, 2**63 - 1]
pairs = list(itertools.product(values, repeat=2))
source = "".join("fn op%d(x: i64, y: i64) -> i64 := %s;\n" % item
                 for item in enumerate(expressions))
