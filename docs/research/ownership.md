# Ownership across pluggable foundations

**Recommendation for the first prototype.** Let a foundation choose its own terms, equality and proof rules. Require every safe executable target to pass the same resource checks after elaboration and before erasing the evidence needed by those checks. Keep the full ownership algorithm open.

## User experience

```nabla
using allocator = &mut scratch {
    let data = try allocate(layout);
    let job = spawn analyze(&data);
    cancel(job);
    scratch.reset();    // reject if the job can still read data
}
```

The diagnostic should point to the borrow at spawn, name scratch and explain which operation confirms the last access. For a scoped task, wait for completion on every exit, including propagated errors. If the task submitted work retaining this storage, joining the host task alone is insufficient. A copy into independently owned staging storage may end the original loan earlier.

**Design direction.** Infer usage and show it in the expanded signature. Accept numeric and named annotations for the same constraint, such as `0` / `erased` and `1` / `linear`. Check explicit claims. Explore affine owners with deterministic cleanup for ordinary buffers. Keep exactly-once obligations for protocols that need them. Moving a handle and granting temporary read access are distinct operations.

A proof of valid dimensions may disappear at runtime. A dimension used to allocate storage still needs a computational source. An erased argument must never select a runtime branch. The default foundation should distinguish Prop and Type. Alternative foundations must explain their own erasure rules.

## Where to put the checks

| Component | Responsibility |
| --- | --- |
| Foundation implementation | Own term representation, type formation, equality, termination and proof admission. Record the kernel version and assumptions. |
| Optional executable lowering | Produce explicit storage identities, ownership transfers, borrows, release events, error exits and completion dependencies with source locations. |
| Shared verifier | Reconstruct obligations from operations. Reject illegal access, stale borrows, missing cleanup and conflicting uses. Check joins and loop edges before dropping metadata. |
| Backend and runtime | Preserve verified constraints, keep storage alive and supply genuine completion events. Recheck transformed IR or justify preservation. |

Keep the foundation interface small. A proof-only implementation need not implement lowering. A future cubical implementation can have its own path terms and conversion algorithm. Never import a theorem merely because another kernel accepted it. Require a checked translation or a visible assumption.

A shared verifier only protects what its input expresses. A dishonest lowering could invent a completion, omit an access or change the mathematical result. Model completion as an unforgeable result of a trusted join or device operation. Restrict raw pointer escape and unchecked foreign calls to visible trusted boundaries. Check or explicitly trust source-to-IR correspondence separately. Loading arbitrary compiler plugins also requires a host security policy.

## Distinguishing experiment

Run `lean docs/research/lean/Ownership.lean` under Lean 4.19.0. The [model](lean/Ownership.lean) tracks shared read loans by arena and borrower. An accepted trace must finish without outstanding loans. The proof checks that if any recorded borrower holds a loan for an arena, resetting that arena is rejected in every modeled state. Lean reports dependencies on `propext` and `Quot.sound` for this theorem.

| Trace | Observed |
| --- | --- |
| Acquire A, release A, reset A | Accepted |
| Acquire A, reset A, release A | Rejected |
| Borrow A while resetting B | Accepted |
| Request cancellation, reset before task release | Rejected |
| Request cancellation, confirm release, reset | Accepted |
| Host task returns while a device loan remains, then reset | Rejected |
| Device completes before reset | Accepted |
| Release on the wrong arena or release twice | Both rejected |

Lean checked that the first two lists are permutations. Operation counts alone cannot distinguish them. This result concerns counts alone. A quantitative type system can also encode sequencing with state-indexed capabilities.

**Negative control.** Rewriting cancel into release causes a forbidden trace to pass. This demonstrates why arbitrary foundation code cannot certify completion by attaching a flag.

**Limits.** The model permits one active loan per arena and borrower pair. It trusts release, handles straight-line traces and never executes real tasks. It omits exclusive mutation, aliases, generations, allocation failures, multiple submissions, liveness and device loss. It is neither a complete borrow checker nor a proof of backend safety.

## Evidence and tradeoffs

- [Idris 2 v0.7.0 multiplicities](https://github.com/idris-lang/Idris2/blob/v0.7.0/docs/source/tutorial/multiplicities.rst) distinguishes erased, exactly-once and unrestricted parameters. Test inference separately from enforcement. These categories alone do not assign provenance.
- [bumpalo 3.16.0](https://github.com/fitzgen/bumpalo/blob/3.16.0/src/lib.rs) allocates through a shared arena reference and requires exclusive access to reset. This allows multiple allocations while tying their validity to the arena. A blanket long-lived exclusive allocator borrow could block the second allocation.
- [Rust 1.85 scoped threads](https://github.com/rust-lang/rust/blob/1.85.0/library/std/src/thread/scoped.rs) join unjoined scoped threads before returning. Scope exit simplifies local reasoning but can delay return.
- [wgpu 24 queue API](https://github.com/gfx-rs/wgpu/blob/v24.0.0/wgpu/src/api/queue.rs) describes completion callbacks and polling requirements. Waiting requires a progress policy. The example models retained storage only.

## Next decision

Compare a lexical region lasting to scope exit with loans ending at last use. Give both versions two allocations in one arena, an early error and a task crossing a conditional branch. Count required annotations and unnecessary rejections. Require both to reject stale handles after an arena is reset and reused. Try two mock frontends with different equality rules against the same verifier before freezing a foundation API.
