# Bounded i64 maps

Import [std.map](../std/map.nbl) with `use std.map;`. For example,
use a source name ID as a key and store the latest binding offset as a value.
Handle the [name pool](names.md) fallback before using an ID as a key.
The map treats zero as an ordinary key and would merge every fallback.

```nabla
use std.map;

fn example() -> MapError!i64 {
    let bindings = try map_new(1);
    try map_put(bindings, 27, 80);
    try map_put(bindings, 27, 120);
    return try map_get(bindings, 27);
}

fn main() -> i64 {
    return match example() { Ok(offset) => offset - 120, Err(e) => 1 };
}
```

- `map_new(limit)` creates an empty I64Map. Limits outside 0 through 40959
  fail with `InvalidLimit`. A zero limit is valid and admits no insertions.
- `map_len(table)` returns the number of distinct keys.
- `map_put(table, key, value)` inserts and returns one, or replaces and
  returns zero. At capacity a new key fails with `Full`. Existing keys
  remain writable. Typed failures leave all entries unchanged.
- `map_get(table, key)` returns the stored value or fails with `Missing`.
  Keys and values accept the full signed i64 range.

Copies share updates. Each table uses one [host buffer](storage.md) until
process exit. Exhausting host slots aborts with E002. Use library-issued
tables and leave the backing handle and storage untouched.

The first word holds the count. Each of 8192 bucket heads links to a chain
of 24-byte records containing a key, value and next offset. The bucket uses
the high 13 bits of a wrapping product to spread aligned offsets across
buckets. Lookup checks the complete key at each step. A pathological bucket
can require a linear scan. The bootstrap map has no deletion operation.

The [trace](../tests/map/trace.nbl) tests a known collision, both signed
extremes, updates at capacity, aliasing, and a full table of aligned keys.
