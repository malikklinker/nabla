# Hosted seed byte storage

The [hosted arena](arena.md) provides typed allocation and slice operations over these buffers.

The seed runtime provides eight independent buffers per process. Each can
hold 0 through 1,048,576 bytes. The runtime reserves 8 MiB for byte data
in static storage. Buffers live until process exit, including empty buffers.
There is no allocator or release operation.

All arguments and results are i64. Calls evaluate arguments left to right.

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


## Expression runtime additions

- `load64(h, offset)` and `store64(h, offset, value)` read and write eight little-endian bytes at any byte alignment. The entire word must fit or E002 reports "word out of bounds". Store returns zero.
- `cursor()` reports the input byte offset. `source_slice(start, end)` copies that half-open range to stdout without moving the cursor. Reversed or out-of-input ranges fail with E002 "invalid source span".
- `decimal(value)` emits a signed decimal integer. `span(start, end)` emits a C source annotation and, when NABLA_REPORT_SPANS is set, a matching stderr record. All three output functions return zero.

## Generic replay and declaration ordering

These compiler intrinsics take i64 arguments and return zero on success.

- `seek(offset)` moves the input cursor to an absolute byte offset, including EOF. A negative offset or one beyond EOF fails with E002 "invalid source offset".
- `diag_instance(start, end)` records a half-open call-site span for structured diagnostics during specialization. A valid span supplies the note "instantiated here" only when no more specific related span exists. Pass `-1, -1` to clear it.
- `stage(1)` starts or resumes one temporary file for output from `emit`, `put`, `decimal`, `source_slice` and `span`. Span reports on stderr remain immediate. `stage(0)` switches back to direct stdout while retaining the file. This lets the compiler write declarations ahead of buffered bodies. `stage(2)` returns to direct output, copies any staged bytes to stdout in order, then closes and resets the file. Call it before exiting to retain staged bytes.

The initial mode is direct output. Invalid modes and more than 64 MiB of
staged output per file fail with E002. Temporary file or output I/O failures
exit with status 74.
