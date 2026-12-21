# Arena-backed i64 slices

Import `std.words` to reserve fixed-length arrays of signed 64-bit integers in a [hosted arena](arena.md). All positions and lengths in the words API count elements.

```nabla
use std.words;

fn example() -> ArenaError!i64 {
    let pool = try arena_new(32);
    let nodes = try words_alloc(pool, 3);
    let marks = try words_alloc(pool, 1);
    let tail = try words_subslice(nodes, 1, 2);
    try words_set(tail, 0, 42);
    try words_set(marks, 0, 1);
    return try words_get(nodes, try words_get(marks, 0));
}
```

The example returns 42. The arrays coexist in one buffer. The subslice aliases the second and third elements of the first array.

- `words_alloc(pool, count)` returns a zero-filled `I64Slice`. Allocation aligns the payload offset to eight bytes, consuming any padding even for an empty request. A negative count returns `InvalidLayout`. Counts beyond the hosted maximum of 131,071 words or the available capacity return `Exhausted` without changing the arena.
- `words_len(view)` checks the generation and layout before returning the length. `words_subslice(view, start, count)` accepts an empty range at the end.
- `words_get(view, index)` reads one word. `words_set(view, index, value)` writes one word and returns zero. Invalid indices or ranges return `Bounds` before scaling by eight. Otherwise a large index such as 2^61 could wrap to the first word.
- Reset invalidates all existing slices, including empty ones. Further access returns `Stale` even after the same storage is reused.

The implementation checks that the byte view fits the used payload, has an aligned offset and contains exactly eight bytes per element. Host word loads and stores use little-endian layout after the eight-byte generation header. The public record fields allow aliases and forged views within a valid payload. Use library-issued values and follow the arena's trust requirements. Aliases provide no synchronization.

The [regression trace](../tests/words/trace.nbl) exercises two live allocations, signed limits, malformed views, reset and the largest hosted slice.
