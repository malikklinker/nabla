# Lexical regions on the hosted arena

```nabla
use std.region;
const Capacity = 16;

fn example() -> ArenaError!i64 {
    let pool = try arena_new(Capacity);
    region scratch using pool {
        let data = try region_alloc(scratch, 2, 1);
        let first = try region_ref(data, 0);
        try region_write(data, 0, 65);
        put(try ref_read(first));
    }
    return try arena_reset(pool);
}

fn main() -> i64 := match example() { Ok(n) => n, Err(e) => 1 };
```

This prints A. A ByteRef is a read-only alias of one byte. Other views
can still update that byte. Copying the byte at reference creation instead
would print a zero byte. No exclusive access or concurrency guarantee follows.

## Lifetime and storage

The [library](../std/region.nbl) stores one live byte per region in the
selected arena. Allocation, alignment and capacity follow the
[arena rules](arena.md). Two regions may share a pool. Closing one clears
only its marker. Storage remains reserved until arena reset. Recycling a
closed marker before reset could revive an escaped view. Reset invalidates
both markers and data through the arena generation. Closing a region twice
or closing an old generation after reset has no effect on newer regions.

RegionSlice supports checked read, write, subslice, reference creation and
overlap-safe copy. Copy checks the source and destination lifetimes before
writing. A closed view reports ArenaError.Stale. A reference to the end
of a slice reports Bounds because it must cover one byte.

## Lowering and checks

For the marked unary hooks in std.region and a matching error type, the
compiler evaluates the allocator expression once, binds the result of
`try region_open(allocator)` and registers `defer region_close(binding)`.
The immutable binding is visible only inside the body. Body defers run
before close, followed by outer cleanup on exit. Fallthrough, return, typed
failure and propagation all close a successfully acquired region. Registering
close before the open succeeds would access an uninitialized value on
exhaustion. Process aborts still bypass cleanup.

E111 rejects a missing or incompatible protocol. E112 rejects returning a
known lexical handle, slice or reference and assigning one into an older
binding. The check follows direct `try` allocation, subslicing, reference
creation and tracked local copies. Helper results, aggregates, projections
and uncertain control flow can obscure origins. The runtime checks remain
necessary. E113 rejects constructing or accessing an opaque representation
from another module, including via aliases and specialized functions.

The compiler trusts the [arena effect marker](arena.md#trust-boundary-and-verification)
and the bundled library's close implementation. Raw storage intrinsics and
forged arena handles remain outside this discipline. The seed translates
the compiler implementation subset only. Run `./nabla test` for the
[two-generation tests](../tests/arena/region.sh), including failed entry,
nested regions, cleanup ordering and an indirect escape.
