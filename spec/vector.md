# Growable i64 vectors

Use [std.vector](../std/vector.nbl) from a file beside the std directory.
A vector can hold symbol IDs or serve as a stack of active bindings.
Save the length on scope entry and truncate on scope exit.

```nabla
use std.vector;

fn scope(ids: I64Vector) -> VectorError!i64 {
    let mark = vector_len(ids);
    let index = try vector_push(ids, 42);
    let id = try vector_get(ids, index);
    try vector_truncate(ids, mark);
    return id;
}

fn main() -> i64 {
    return match scope(vector_new()) { Ok(id) => id - 42, Err(e) => 1 };
}
```

| Call | Success | Typed failure |
| --- | --- | --- |
| `vector_new()` | Fresh empty I64Vector | See runtime limits below |
| `vector_len(vec)` | Current number of elements | None |
| `vector_push(vec, value)` | Append and return the zero-based index | Full at 131,071 elements |
| `vector_get(vec, index)` | Return the element | Bounds outside [0, length) |
| `vector_set(vec, index, value)` | Replace the element and return zero | Bounds outside [0, length) |
| `vector_pop(vec)` | Remove and return the last element | Bounds when empty |
| `vector_truncate(vec, length)` | Keep the requested prefix and return zero | Bounds for negative lengths or growth |

Typed failures leave the vector unchanged. Copies share storage and length.
Indices remain valid across pushes, but an index removed by truncation or pop
can refer to a different element after reuse.

Each vector consumes one [host buffer](storage.md) until process exit. The first
eight bytes store the length, followed by one eight-byte word per element.
The runtime reserves the full buffer up front, so appending requires no
reallocation. A ninth buffer in one process aborts with E002. Use only
library-issued vectors and leave the storage handle and header untouched.
The bootstrap language has no private fields or ownership checks.

The [trace](../tests/vector/trace.nbl) exercises aliasing, hostile indices,
signed extremes, scope restoration, exhaustion and reuse on both generations.
