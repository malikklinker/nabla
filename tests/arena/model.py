"""Generate deterministic traces using Python integers and snapshot copies."""
import random

rng = random.Random(7324)
print("""use arena;
fn exercise() -> ArenaError!i64 {
    let pool = try arena_new(1048568);
""")
cursor = 0
for i in range(96):
    size = rng.randrange(0, 257)
    align = 1 << rng.randrange(0, 17)
    offset = ((cursor + align - 1) // align) * align
    if offset + size > 1048568 or i % 24 == 0:
        print("    try arena_reset(pool);")
        offset = 0
    cursor = offset + size
    print(f"    let v{i} = try arena_alloc(pool, {size}, {align});")
    print(f"    if (v{i}.offset != {offset} || arena_used(pool) != {cursor}) {{ return 1; }}")

print("""    try arena_reset(pool);
    let data = try arena_alloc(pool, 32, 1);
    var i = 0;
    while (i < 32) {
        try slice_write(data, i, i + 32);
        i = i + 1;
    }""")
data = bytearray(range(32, 64))
expected = bytearray()
cases = [(0, 3, 23), (5, 0, 20), (8, 8, 7), (0, 25, 7), (32, 0, 0)]
# Shift by one in each direction at the payload boundary. Use distinct
# high bytes for each shift and check the entire buffer, including guards.
shifts = []
for length in (7, 8, 9, 16, 23):
    end = 32 - length
    shifts.extend([(end - 1, end, length), (end, end - 1, length)])
for index, (src, dst, length) in enumerate(cases + shifts):
    if index >= len(cases):
        data = bytearray(range(224, 256))
        print("    i = 0; while (i < 32) { try slice_write(data, i, 224 + i); i = i + 1; }")
    data[dst:dst + length] = data[src:src + length]
    print(f"    if (try slice_copy(try subslice(data, {dst}, {length}), "
          f"try subslice(data, {src}, {length})) != {length}) {{ return 2; }}")
    print("    i = 0; while (i < 32) { put(try slice_read(data, i)); i = i + 1; }")
    expected.extend(data)
with open("expected", "wb") as output:
    output.write(expected)
print("""    return 0;
}
fn main() -> i64 := match exercise() { Ok(n) => n, Err(e) => 3 };
""")
