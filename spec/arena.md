# Hosted arena prototype

The first [arena library](../std/arena.nbl) uses ordinary Nabla records, byte buffers and typed errors. Use `use std.arena;` from a sibling of the std directory. An example client follows.

```nabla
use std.arena;

fn example() -> ArenaError!i64 {
    let scratch = try arena_new(128);
    let data = try arena_alloc(scratch, 16, 8);
    let part = try subslice(data, 4, 2);
    try slice_write(part, 0, 65);
    put(try slice_read(data, 4));
    return try arena_reset(scratch);
}

fn main() -> i64 := match example() { Ok(status) => status, Err(error) => 1 };
```

This prints A. A subslice aliases its parent. Passing a slice by value copies the view. Passing an arena by value shares its buffer and generation counter. Different calls to arena_new consume independent [hosted buffer slots](storage.md). A ninth buffer request still aborts in the host. Reset retains the slot.

## Allocation contract

- Capacity ranges from zero to 1,048,568 bytes, reserving eight bytes for the generation. Alignment is a power of two from 1 through 1,048,576. It applies to offsets from the payload origin. No physical address alignment is promised.
- Allocation advances to the next aligned offset, even for zero bytes, then reserves the requested count. Padding counts against capacity. The allocator checks capacity before growth. Invalid layouts and exhausted requests leave prior bytes and the used count unchanged.
- Reads and writes use byte indices. Values must be in 0 through 255. Slicing checks the whole range, including for empty views. A zero-length range at the end is valid.
- Copy writes the source length into the destination prefix and returns the count. Validate the source then the destination before writing. Preserve the original source bytes for overlapping views. For example copying the first three bytes of ABCD to offset one gives AABC. A forward-only loop would yield AAAA.
- Reset increments the generation before reclaiming the payload. Old slices fail with Stale even after reuse of the same offset. Growth exposes zeroed bytes. At the largest signed generation, reset returns Retired without changing the arena.

## Trust boundary and verification

Checks run at access time. Callers must use library-issued values and avoid direct operations on the backing buffer. Public constructors and raw host intrinsics can bypass this discipline. The compiler has no static borrow check, exclusive mutable reference, device lifetime or concurrency rule here. The next ownership test should reject a reset followed by a read of an earlier slice before code generation.

Run `./nabla test` to compare both compiler generations against the [trace](../tests/arena/trace.nbl) and [integer and byte-copy model](../tests/arena/model.py). Generated C for the arena revision of compiler/main.nbl has SHA-256 `9cc43155bd677921a19fa2e90a31d0c35ddae6d52168d2459204785fa3156f85` on the documented bootstrap host.
