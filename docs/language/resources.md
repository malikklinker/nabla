# Ownership, allocation and concurrency

**Commitment.** Let callers choose storage and inspect where it came from. A generic allocator interface determines how to allocate. A value selects which arena owns a particular buffer.

```nabla
type Allocator<A: Type> {
    allocate: (&mut A, Layout) -> AllocError!Block,
    free: (&mut A, Block) -> Unit,
}

using allocator = &mut scratch {
    let tmp = try allocate(layout);
    consume(tmp);
}
```

**Proposal.** Use lexical capabilities with an explicit argument form. Show resolved allocator, lifetime, layout and effects on request. A reference to scratch memory must become unusable after reset. Test two arenas of the same type, aligned buffers, failure during growth and a device transfer still using host memory. Compare borrowing, regions and affine resources before deciding the lifetime syntax.

See the [hosted arena prototype](../../spec/arena.md) for executable allocation, copying and generation checks.

## Concurrency

Try one function body parameterized by an IO implementation. Compare blocking, suspended and deterministic test execution. Surface potential suspension, cancellation and captures even if callers need no async-specific signature. A scoped task borrowing an arena must finish or complete cancellation before release. Test one failing sibling while another owns a buffer.

**Open.** Which handles can cross threads? How is progress guaranteed when a blocking operation runs in a worker pool? How should cancellation interact with cleanup and the [error policy](errors.md)? Keep task scheduling independent of permission to reorder arithmetic.

See the [ownership experiment](../research/ownership.md) for the proposed foundation interface and checked arena traces.
