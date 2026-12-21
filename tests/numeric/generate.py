"""Write a Nabla program to stdout and its expected bit strings to argv[1]."""

import sys

MAX = (1 << 63) - 1
MIN = -(1 << 63)
VALUES = (MIN, MIN + 1, -4294967296, -2, -1, 0, 1, 2, 4294967296,
          0x123456789ABCDEF, MAX - 1, MAX)


def literal(value):
    if value == MIN:
        return f"(0 - {MAX} - 1)"
    if value < 0:
        return f"(0 - {-value})"
    return str(value)


def cases():
    for a in VALUES:
        for b in VALUES:
            x, y = literal(a), literal(b)
            yield f"{x} + {y}", a + b
            yield f"{x} - {y}", a - b
            yield f"{x} * {y}", a * b
            yield f"{x} - {y} - 3", (a - b) - 3
            yield f"{x} - {y} * 3", a - (b * 3)
            yield f"({x} - {y}) * 3", (a - b) * 3
            yield f"{x} * 3 + {y}", (a * 3) + b


# Emit the sign bit, then shift the next bit into place by doubling.
print("""fn bits(value: i64) -> i64 {
    var x = value;
    var i = 0;
    while (i < 64) {
        if (x < 0) { put(49); } else { put(48); }
        x = x + x;
        i = i + 1;
    }
    put(10);
    return 0;
}

fn main() -> i64 {""")
with open(sys.argv[1], "w", encoding="ascii") as expected:
    for expression, exact in cases():
        print(f'    emit("{expression} = "); bits({expression});')
        print(f"{expression} = {exact % (1 << 64):064b}", file=expected)
print("    return 0;\n}")
