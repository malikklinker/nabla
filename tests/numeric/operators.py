"""Compare folded and runtime operators against independent expected values."""
import sys

cases = [
    ("7 + 4", 11), ("7 - 4", 3), ("7 * 4", 28),
    ("7 == 7", 1), ("7 != 7", 0), ("7 < 7", 0), ("7 <= 7", 1),
    ("7 > 7", 0), ("7 >= 7", 1), ("7 && 4", 1), ("0 || 4", 1),
    ("2 + 3 * 4 == 14 && 9 > 5 || 0", 1), ("8 - 4 - 2", 2),
    ("9223372036854775807 + 1", -(1 << 63)),
    ("7 < 4", 0), ("7 > 4", 1), ("7 <= 4", 0), ("4 >= 7", 0),
    ("7 != 4", 1), ("7 == 4", 0), ("0 && 4", 0), ("0 || 0", 0),
]
print("fn main() -> i64 {")
with open(sys.argv[1], "w") as expected:
    for expr, value in cases:
        print("decimal(%s); put(10); decimal(comptime(%s)); put(10);" % (expr, expr))
        print(value, value, sep="\n", file=expected)
print("return 0; }")
