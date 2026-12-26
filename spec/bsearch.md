# Binary search over sorted i64 slices

Import `std.bsearch` to find lower-bound indices in a sorted, read-only `I64Slice` backed by [`std.words`](words.md).

```nabla
use std.words;
use std.bsearch;

fn lookup_bucket(table: I64Slice, value: i64) -> ArenaError!i64 {
    return try bsearch_lower_bound(table, value);
}
```

The [standalone example](../examples/bsearch.nbl) builds a sorted table of signed thresholds and prints the lower-bound index for each probe value.

## Operations

| Operation | Result |
| --- | --- |
| `bsearch_lower_bound(view, target)` | `ArenaError!i64`: smallest index `i` in `[0, length]` with `view[i] >= target`, or `length` if every element is `< target` |
| `bsearch_midpoint(low, high)` | `i64`: `low + floor((high - low) / 2)` without division or forming `low + high` |

## Contract

### Preconditions

- `bsearch_lower_bound(view, target)`: `view` must be sorted in ascending (non-decreasing) signed `i64` order. Unsorted outer elements outside a sorted subslice do not affect the search.
- `bsearch_midpoint(low, high)`: `0 <= low <= high` (signed `i64`, so `high - low` is in `[0, INT64_MAX]`).

### Behavior preserved

- Returns the smallest index `i` in `[0, length]` with `view[i] >= target`, or `length` if every element is strictly less than `target`.
- For duplicates equal to `target`, returns the first matching index.
- An empty valid slice returns `0` after validating its layout and generation.
- Elements are compared with signed `<` directly rather than subtracting `view[mid] - target`, so signed extrema (`INT64_MIN` and `INT64_MAX`) cannot overflow.
- `bsearch_midpoint` computes `low + floor((high - low) / 2)` without division and without forming `low + high`. Its recursive helper `bsearch_half_step` stops once `span - double < double`, keeping `double <= 2^62` and every intermediate value in `[0, INT64_MAX]`.
- Read-only: `bsearch_lower_bound` performs no writes and never mutates the input slice.
- Performs O(log n) validated element reads via `words_get`. `bsearch_half_step` uses O(log(high - low)) call depth: at most 62 frames for any `0 <= low <= high <= INT64_MAX` (and at most 17 frames for valid hosted `I64Slice` lengths up to 131,071).

### When the precondition fails

Calling `bsearch_lower_bound` on an unsorted slice can return a wrong index. For example, on `[0, 20, 10]` with target `10`:

1. `low = 0, high = 3`, `mid = 1`: `view[1] == 20 >= 10`, so `high` becomes `1`.
2. `low = 0, high = 1`, `mid = 0`: `view[0] == 0 < 10`, so `low` becomes `1`.
3. Loop ends and returns `1` (where `view[1] == 20`), missing `10` at index `2`.

The library does not check sortedness at runtime because doing so would require linear work.

## Validation and trust boundary

`bsearch_lower_bound` calls `words_len(view)` before entering the loop and `words_get(view, mid)` on each probe. Stale views (including empty views after `arena_reset`) fail with `ArenaError.Stale`. Forged lengths or unaligned byte views (including forged empty views with an unaligned offset) fail with `ArenaError.InvalidLayout`.

This module introduces zero raw storage accesses (`load64`, `store64`, `bytes_get`, `bytes_set`, or offset arithmetic). It relies solely on the public `std.words` API and inherits the arena's trust assumptions.

See the [regression trace](../tests/bsearch/trace.nbl) and [example](../examples/bsearch.nbl).
