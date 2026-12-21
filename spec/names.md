# Source name IDs

[std.names](../std/names.nbl) interns complete identifier tokens in the
immutable input of one compiler invocation. Use `names_new()` once and pass
the returned handle to `name_intern(handle, start, end)`. Neither operation
moves the input cursor.

Offsets describe a nonempty half-open byte range. The caller must supply
the same end for any given start. For example, given `abc` at offset zero,
asking for both `a` and `abc` at that offset could give different spellings
the same ID. The scanner provides unique token boundaries. Use the
[byte string interner](interner.md) for arbitrary slices.

The first insertion of each spelling returns its start plus one. Later
insertions of the same bytes return that ID even when scanning an earlier
occurrence. For example, interning the second `x` in `x x` first gives ID 3
for both. Keep original spans for diagnostics. IDs are local to a table.

Zero signals an invalid range or lack of room for a new spelling. Callers
must compare original spellings if either ID is zero. Already interned names
remain available at capacity.

The table consumes one [host buffer](storage.md). It stores 8192 zero-filled
bucket heads followed by up to 40960 records containing start, length and
next link. Hashing multiplies by 17 and adds each byte modulo 8192. Equality
always checks length and source bytes, so collisions affect only cost.
A pathological bucket can require a linear scan. Only library-issued handles
with intact storage are valid. Exhausting the host buffer slots aborts the
process with E002.

The [test](../tests/names/check.sh) appends colliding names and enough
distinct tokens to overflow the table, then feeds each executable its
own expanded source.
