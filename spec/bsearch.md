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

### Internal helper

`bsearch_step(view, length, target, step)` is an internal helper that is module-visible only because Nabla 0.1 has no `private` keyword (matching `arena_floor` and `words_offset`). Do not call it directly.

- Preconditions: `view` is a valid, sorted (non-decreasing signed `i64`) slice of length `length >= 1`, and `step` is a power of two with `1 <= step <= length`.
- Postcondition: returns the greatest multiple of `step` in `[0, length]` whose prefix elements are all strictly less than `target`, i.e., `floor(lower_bound / step) * step`.

## Contract

### Preconditions

- `bsearch_lower_bound(view, target)`: `view` must be sorted in ascending (non-decreasing) signed `i64` order. Unsorted outer elements outside a sorted subslice do not affect the search.

### Behavior preserved

- Returns the smallest index `i` in `[0, length]` with `view[i] >= target`, or `length` if every element is strictly less than `target`.
- For duplicates equal to `target`, returns the first matching index.
- An empty valid slice returns `0` after validating its layout and generation.
- Read-only: `bsearch_lower_bound` performs no writes and never mutates the input slice.

### Complexity and overflow safety

- Empty valid slice (`length == 0`): 0 recursive calls and 0 `words_get` probes after `words_len` validation.
- Non-empty slice (`length >= 1`): **exact** call depth / recursive frames = `floor(log2(length)) + 1`, **at most** `floor(log2(length)) + 1` `words_get` probes, and O(1) arithmetic per frame — **O(log n) total arithmetic, probes, and call stack**. For hosted `I64Slice` lengths up to `131,071`, this is at most `17` frames and `17` probes, and `step` never exceeds `65,536`.
- Overflow safety: `step <= length - step` prevents `step + step` from exceeding `length`; `0 <= count <= length` keeps `length - count >= 0`; `step <= length - count` with `step >= 1` keeps `count + step - 1` inside `[0, length - 1]`. Elements are compared with signed `<` directly without subtraction, so signed extrema (`INT64_MIN` and `INT64_MAX`) cannot overflow.

### When the precondition fails

Calling `bsearch_lower_bound` on an unsorted slice can return a wrong index. For example, on `[0, 20, 10]` with target `10`:

1. `length = 3`: doubles `step` from `1` to `2` (`2 <= 3 - 2` is false, stops).
2. At `step = 2`, `count = 0`: `2 <= 3 - 0` holds, probes `view[1] == 20`; `20 < 10` is false, returns `count = 0`.
3. At `step = 1`, `count = 0`: `1 <= 3 - 0` holds, probes `view[0] == 0`; `0 < 10` is true, returns `1` (where `view[1] == 20`), missing `10` at index `2`.

The library does not check sortedness at runtime because doing so would require linear work.

## Validation and trust boundary

`bsearch_lower_bound` calls `words_len(view)` before dispatching to `bsearch_step`, which calls `words_get(view, count + step - 1)` on each probe. Errors propagate from `std.words` and `std.arena` in the following exact precedence order:

1. Invalid owner handle, capacity, used count, or negative epoch (`arena_epoch`) -> `ArenaError.InvalidLayout`.
2. Generation mismatch after `arena_reset` (including empty views, taking precedence over bounds, alignment, and length checks) -> `ArenaError.Stale`.
3. Forged out-of-bounds `ByteSlice` (`offset < 0`, `bytes.length < 0`, or `bytes.length > arena_used - offset`, including forged empty views past `arena_used`) -> `ArenaError.Bounds`.
4. Mismatched or out-of-range `I64Slice.length` (`< 0`, `> 131071`, or `length * 8 != bytes.length`) or unaligned byte offset (including unaligned empty views) -> `ArenaError.InvalidLayout`.

This module introduces zero raw storage accesses (`load64`, `store64`, `bytes_get`, `bytes_set`, or offset arithmetic). It relies solely on the public `std.words` API and inherits the trust assumptions of `std.words` and `std.arena`.

See the [regression trace](../tests/bsearch/trace.nbl) and [example](../examples/bsearch.nbl).
