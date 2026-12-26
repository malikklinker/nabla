# Word slice reductions

Import `std.reduce` to compute read-only sums and signed extrema over [arena-backed `I64Slice` views](words.md).

```nabla
use std.words;
use std.reduce;

fn summarize(view: I64Slice) -> ArenaError!i64 {
    let total = try reduce_sum(view);
    let low = match try reduce_min(view) {
        ReduceValue.Empty => 0,
        ReduceValue.Value(v) => v
    };
    return total - low;
}
```

All operations delegate storage validation and element access solely to `std.words` (`words_len` and `words_get`) and never mutate the slice. They run in O(n) time and O(1) extra space, without allocating or copying elements.

| Symbol | Type / Signature | Behavior |
| --- | --- | --- |
| `ReduceValue` | `enum ReduceValue { Empty, Value(i64) }` | Distinguishes an empty valid slice from an extremum value |
| `reduce_sum(view)` | `ArenaError!i64` | Wrapping two's-complement sum modulo 2^64; returns `0` for an empty valid slice |
| `reduce_min(view)` | `ArenaError!ReduceValue` | Smallest element under signed `i64` comparison, or `ReduceValue.Empty` |
| `reduce_max(view)` | `ArenaError!ReduceValue` | Largest element under signed `i64` comparison, or `ReduceValue.Empty` |

## Semantics and preconditions

- `reduce_sum` accumulates with wrapping signed 64-bit addition (`total = total + value`), matching Nabla 0.1 host arithmetic (`-fwrapv`). It does **not** saturate, trap, or compute exact unbounded integers. For example, assuming unbounded arithmetic is wrong for `[9223372036854775807, 1]`: `reduce_sum` returns `-9223372036854775808` (`INT64_MIN`). Likewise, `[9223372036854775807, 9223372036854775807]` wraps to `-2`.
- `reduce_min` and `reduce_max` compare elements using signed `<` and `>`. Negative values order below zero and below positive values (`-9223372036854775808` is strictly less than `-1`, `0`, and `9223372036854775807`).
- Empty valid slices return `0` for `reduce_sum` and `ReduceValue.Empty` for `reduce_min` and `reduce_max`.
- Every function calls `words_len(view)` before inspecting elements, so stale views (including empty slices after `arena_reset`) fail with `ArenaError.Stale` and malformed views (including forged lengths or unaligned empty byte slices) fail with `ArenaError.InvalidLayout`.
- No elements are written. Because `I64Slice` exposes its underlying fields and `std.words` allows aliases, callers must follow the arena's trust and aliasing rules; concurrent mutation is unsynchronized.

## Trust boundary

`std.reduce` introduces no raw storage calls (`load64`, `store64`, `bytes_*`) and no manual offset scaling. It depends solely on the public `std.words` interface (`words_len`, `words_get`) and transitively on `std.arena`.

See the [executable trace](../tests/reduce/trace.nbl) and the [standalone example](../examples/reduce.nbl).
