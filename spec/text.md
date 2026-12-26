# Byte text views

Import `std.text` to keep token spellings as read-only views into an [arena](arena.md). For example, the caller can pass a source slice containing the bytes of `foo(bar)` to this function and receive a view of `foo`.

```nabla
use std.text;

fn before_paren(source: ByteSlice) -> ArenaError!Text {
    let line = try text_view(source);
    let end = try text_find_byte(line, 40);
    if (end < 0) { return line; }
    return try text_slice(line, 0, end);
}
```

All operations return a result with `ArenaError`. Positions and lengths count bytes relative to the view. Zero and 255 are ordinary data. No UTF-8 validation, normalization or terminator is required.

| Operation | Success value |
| --- | --- |
| `text_view(slice)` | A checked view of the whole byte slice |
| `text_slice(value, start, count)` | A view of count bytes from start, allowing zero bytes at the end |
| `text_len(value)` | Current view length |
| `text_at(value, index)` | Unsigned byte at index |
| `text_compare(left, right)` | −1, 0 or 1 in unsigned lexicographic order, shorter prefix first |
| `text_find_byte(value, byte)` | First matching index or −1. Values outside 0 through 255 fail with InvalidByte |
| `text_find(value, needle)` | First matching start or −1. An empty needle matches at zero |

Views require no allocation or copying. Byte search takes linear time.

Substring search uses the Crochemore–Perrin Two-Way algorithm. For a view of length n and needle of length m it takes O(n + m) worst-case time and O(1) auxiliary space. It checks the first start with a matching initial byte before computing the critical split. On a mismatch, it resumes at the next byte so overlapping matches are still possible. For example, searching `AAAB` for `AAB` must return 1. Skipping the whole matched prefix on a mismatch would miss it.

The interface exposes no writes. The underlying slice remains accessible through the public `bytes` field, and writes through aliases are visible. Keep the source unchanged while tokens refer to it. Resetting the arena invalidates every derived view, including empty views. Comparisons and searches validate both text operands from left to right before using their lengths. See the [executable cases](../tests/text/trace.nbl) and [generated substring comparisons](../tests/text/find.py).
