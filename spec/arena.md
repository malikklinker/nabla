# Hosted arena prototype

The first [arena library](../std/arena.nbl) uses ordinary Nabla records, byte buffers and typed errors. Use `use std.arena;` from any local source file. See [lexical regions](regions.md) for scoped access. An example client follows.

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

## Compile-time stale borrows

The B9 check follows local bindings in one function. A successful
`try arena_new` creates a distinct owner. Each `try arena_alloc` creates a new
view of that owner. Copying a handle or slice preserves its identity,
and `try subslice` retains the original view's lifetime.

```nabla
fn invalid() -> ArenaError!i64 {
    let pool = try arena_new(2);
    let first = try arena_alloc(pool, 1, 1);
    let second = try arena_alloc(pool, 1, 1);
    try slice_copy(second, first);
    try arena_reset(pool);
    return try slice_read(first, 0);
}
```

Both allocations and the copy are valid. E110 highlights `first` in the read
and points to the reset. A later allocation at the same offset cannot revive
an old view. Moving the read before reset changes the program's behavior.

The check applies to direct `try` calls to `slice_read`, `slice_write`,
`slice_check`, `subslice` and both arguments of `slice_copy`. It checks after
argument evaluation. A successful `try arena_reset` invalidates earlier views
on the continuing path. After an if/else, a reset is definite only when all
arms reaching the next statement reset that owner. The diagnostic shows one
such reset. An exhaustive match likewise retains resets common to every arm.
A loop body, a short-circuit right operand or just one of several match arms
cannot establish a definite reset after that construct.

A straight-line assignment replaces only the destination's identity. For
example, after `let saved = current;`, resetting the pool and assigning a
fresh allocation to `current` allows reads of `current`. Reading `saved` with
`try` still raises E110. An assignment from an unknown source drops the
previous identity.

After an if, a variable keeps its identity when all continuing arms end
with the same pre-existing view or handle. An arm without an assignment
keeps the incoming value. An arm that returns or fails contributes no
value. For example, if both arms assign `saved` to `current`, a subsequent
`try slice_read(current, 0)` reports E110 after a reset of their owner.

If both arms continue and the final value on each arm is a view allocated
within that arm, the checker can retain their common owner. Both views must
trace to the same arena known before the branch. Copies and subslices
preserve this fact. Only a definite reset of that owner **after the join**
can establish E110 for the joined view. For example, if both arms reset
the pool, one might allocate its replacement after the reset. Rejecting
an immediate read would reject that live path.

The event log records this fact as a view after the resets common to both
arms. This ordering says nothing about the view's freshness on entry to
the join. Distinct or unknown owners, owners created in the arms and a
mix of incoming and newly allocated views still rely on runtime checks.
When exactly one arm continues, the checker keeps that arm's allocations
and resets in order, including new owners. It unlinks block-local names
before their slots can be reused.

The checker forgets all mutable identities
before checking a loop condition, since a subsequent iteration can observe
values assigned by the body. Immutable copies survive both joins.

Explicitly matching a slice operation still allows a program to inspect
`ArenaError.Stale`. A reset that may have happened, calls
through helpers, stored results, projections and loop back edges retain runtime
checks. The pass does not infer effects across functions or prove reachability.

## Trust boundary and verification

Allocation, reset and slice operations check the owner before mutating data. They return `InvalidLayout` for a handle outside the eight hosted slots, an out-of-range capacity, a missing or truncated header, a negative stored generation or a payload longer than the declared capacity. For example, after allocating two bytes in `pool`, a read through a view with owner `Arena(pool.storage, 1)` fails even at index zero. For a valid owner, slice checks test the generation first, then the view against the used payload and the requested range against the view.

The hosted library opts into these operation names and effects with the exact
first line `// @nabla-arena-v1`. The loader preserves that comment when it masks
module headers. The compiler associates effects with declarations in that file,
so ordinary functions in other files can use the same spellings without opting
in. The marker asserts a contract and does not authenticate the implementation.
Removing it disables this static check. The compiler uses the unused tail of the
bounded signature buffer for the per-function event log. The Rust seed still
only translates compiler code and does not check user borrows.

Exclusive references, device lifetimes and concurrency remain open.

The [borrow tests](../tests/arena/borrow.sh) compare successful output and
generated C across both generations, and check E110 and both source spans
for invalid clients. The [mutable case](../tests/arena/borrow-mutable.nbl)
checks replacement after reset, branch joins, helper results and loop-carried
values. The [join case](../tests/arena/borrow-join.nbl) distinguishes fresh
and stale assignments. The [then](../tests/arena/borrow-fail/allocated-then.nbl)
and [else](../tests/arena/borrow-fail/allocated-else.nbl) cases diagnose
stale allocations on the only continuing arm.
The [same-owner case](../tests/arena/borrow-fail/allocated-both.nbl)
and [nested case](../tests/arena/borrow-fail/allocated-nested.nbl) require
E110 after a later reset. The [distinct-owner case](../tests/arena/borrow-distinct.nbl)
observes both a runtime Stale and a live read. The [reset-order case](../tests/arena/borrow-reset-order.nbl)
checks a live replacement even when both arms reset the owner.

The public constructors allow forged views. Use only library-issued arenas and slices. An unissued handle inside the slot range still triggers E002 when queried. `arena_used` is a raw length query that requires a valid arena. The header stores only the generation, so the library cannot authenticate a plausible replacement capacity, distinguish allocation boundaries within the payload or stop callers from forging an epoch. Direct buffer writes can invalidate these checks.

Run `./nabla test` to compare both compiler generations against the [trace](../tests/arena/trace.nbl), [malformed owner cases](../tests/arena/invalid.nbl) and [integer and byte-copy model](../tests/arena/model.py). Generated C for the arena revision of compiler/main.nbl has SHA-256 `9cc43155bd677921a19fa2e90a31d0c35ddae6d52168d2459204785fa3156f85` on the documented bootstrap host.
