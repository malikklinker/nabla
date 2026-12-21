# Interning byte strings

Import `std.interner` with the bundled module loader. The module imports
[arena](arena.md) for checked input slices. For example, a scanner can save
a token's spelling before resetting its scratch arena.

```nabla
fn remember(pool: Interner, token: ByteSlice) -> InternError!StringId {
    return try intern(pool, token);
}
```

- `interner_new(limit)` reserves room for up to `limit` distinct strings.
  Values outside 0 through 131071 fail with `InvalidLimit`.
- `intern(pool, token)` checks the slice before searching. A stale or invalid
  slice fails with `InvalidSource`. Equality compares all bytes, including
  zero and 255. Empty strings are valid. New strings are copied, so editing
  or resetting the source leaves previously issued IDs and bytes intact.
- `intern_count(pool)` counts distinct strings. Copies of a pool share state.
  Compare `id.index` within one pool. Across pools also compare `id.owner`.
- `intern_len(pool, id)` and `intern_byte(pool, id, index)` reject foreign
  or out-of-range IDs with `InvalidId`. Byte indices start at zero. A
  negative index or one at or beyond the length fails with `Bounds`.

Each pool consumes one [host buffer](storage.md). Its count and directory
of end offsets use `8 + 8 * limit` bytes of the 1 MiB. The remaining space
holds packed bytes. For example, a limit of 1024 leaves 1,040,376 bytes.
A new spelling that exceeds either limit fails with `Full` without changing
the pool. An existing spelling still succeeds. Interning scans the directory
linearly. Reading the length or an individual byte takes constant time.

Use only library-issued pools and arenas. Public constructors and raw buffer
operations can violate these invariants. An ID has a pool tag and index.
Runtime buffer exhaustion still aborts with E002.

The [trace](../tests/interner/trace.nbl) covers duplicate and distinct
spellings, source mutation and reset, invalid IDs and both limits.
