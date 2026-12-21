# Hosted seed byte storage

The seed runtime provides eight independent buffers per process. Each can
hold 0 through 1,048,576 bytes. The runtime reserves 8 MiB for byte data
in static storage. Buffers live until process exit, including empty buffers.
There is no allocator or release operation.

All arguments and results are i64. Keep mutations in separate statements
because the seed backend inherits C argument evaluation order.

| Call | Result and effect |
| --- | --- |
| `bytes_new(size)` | Return a fresh positive handle to a zero-filled buffer of the given size. |
| `bytes_len(h)` | Return the current size. |
| `bytes_resize(h, size)` | Preserve the common prefix, discard truncated bytes and zero-fill newly visible bytes. Return 0. |
| `bytes_get(h, i)` | Return the unsigned byte at zero-based index i. |
| `bytes_set(h, i, value)` | Store a value from 0 through 255. Return 0. |

Handles are stable integers. Copies refer to the same buffer. Any code
can use an issued handle. This trusted seed ABI provides no ownership or
access control.

On failure, the runtime writes `E002 storage: REASON` followed by LF to
stderr and exits 1. It checks handles first, then sizes or indices, then
byte values. Creation checks size before the slot limit.

| Reason | Condition |
| --- | --- |
| invalid handle | The handle has never been issued. |
| invalid size | The requested size is negative or exceeds 1 MiB. |
| too many buffers | A ninth buffer is requested. |
| index out of bounds | The index is negative or at least the current size. |
| invalid byte | The value is outside 0 through 255. |

For example, after `let h = bytes_new(1);`, calling `bytes_set(h, 0, 256);`
fails. This catches narrowing mistakes. Shrinking a buffer to zero and then
growing it to one makes `bytes_get(h, 0)` return zero regardless of its
previous contents.
