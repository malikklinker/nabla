# How should Nabla check its own compiler passes?

**Proposal.** Share a graph representation across lowering stages. Give each
stage its own legal operations and an opaque Nabla type for a checked revision.
Require separate evidence that a rewrite preserves the source contract.
Start with functions. Keep the C bootstrap as a reference while LLVM integration
remains a separate task.

## The first contract

Consider `fn both(x: i64) -> i64 := x && put(65);`. On normal IO, both paths
return zero. Only the nonzero path writes A. Constant-folding the whole
expression to zero or exchanging the branch targets preserves the return
value and changes observable behavior. A type checker can accept either bug.

The proposed semantic graph represents the RHS as a region with a yield.
An eager call passed as an operand to `and` would have already written A.
Here is illustrative IR, with a separate predicate type and explicit conversion
back to the language's zero or one.

```text
%p = nonzero %x
%q = short_and %p {
    %r = put 65
    yield nonzero %r
}
return to_i64 %q
```

One executable lowering uses block arguments for joins.

```text
entry(%x: i64):
    %p = nonzero %x
    cond_br %p, rhs(), done(false)
rhs():
    %r = put 65
    %q = nonzero %r
    br done(%q)
done(%v: pred):
    return to_i64 %v
```

The two paths must preserve the output trace, its order and the outcome.
Preserve IO failure on the taken path too. The experiment below assumes
successful IO. Processing the RHS eagerly is permitted only when speculation
is justified, including absence of effects, traps, failures and divergence.
The current [scalar subset](../../spec/scalar-ir.md) meets this condition by
rejecting calls. Keep that behavior until the branch representation exists.

## Data model

Use a common storage and traversal library. These are proposed invariants
for the first graph, independent of the eventual byte layout.

| Object | Contents | What the checker enforces |
| --- | --- | --- |
| Revision | Function identity, generation, signature, root region, dependency revisions, arithmetic and effect contracts | All referenced definitions belong to this snapshot or its explicit dependencies |
| Region | Owner and ordered blocks, one entry, explicit inputs | Nested regions access outer values through declared captures. A branch stays in its region |
| Block | Typed arguments and ordered operations | Exactly one terminator, last. Every edge supplies arguments of the target arity and types |
| Operation | Closed opcode, operands, result types, attributes, nested regions and successor edges | The stage permits the opcode. Its signature, effects and terminator rules match the opcode definition |
| Value | Block argument or operation result, identified by owner and ordinal | Exactly one definition. It dominates each use and precedes it within a block |
| Location | File and byte range, with optional parent for generated operations | Diagnostics can follow a rewrite to its origin. Spelling never identifies a value |
| Evidence | Claim, subject IDs, scope, premises, rule and dependency revisions | The checker can replay the rule at the use site under the same assumptions |

Use distinct nominal record types for block, operation and value IDs. A Nabla
alias of i64 cannot prevent mixing them up. Check ownership and ranges before
dereferencing any ID. Derive use lists and predecessor lists from operands and
edges. Reject duplicate definitions, dangling edges and unreachable blocks in
the first version. Validate structure before computing dominance or interpreting
operations. Start with i64, predicates, wrapping arithmetic, comparisons,
conditional regions, branches, yield and return. Add byte output as the first
effect. Reject unknown operations.

Define each opcode once with an exhaustive Nabla enum and explicit rules for
types, behavior, failure and effects. Keep the interpreter separate from
rewrite rules. For example, wrapping add must preserve all 64 bits, so emitting
LLVM `add nsw` needs a signed no-overflow justification. The input pair
`(9223372036854775807, 1)` distinguishes those contracts.

## What the types buy us

| Operation | Input | Output |
| --- | --- | --- |
| Check semantic graph | Frozen semantic revision | Checked semantic revision or diagnostics |
| Produce a lowering | Checked semantic revision | Executable candidate and any proposed evidence |
| Check executable graph | Frozen candidate | Checked executable revision or diagnostics |
| Validate translation | Both checked revisions and evidence | Validated pair or unmet obligations |
| Emit LLVM | Validated pair | LLVM module subject to LLVM verification |

The validating module alone constructs the pair. Emission reads the target
from that pair. Taking a separate target and a success flag would allow a
caller to substitute unrelated code. Semantic rewrites follow the same rule
with two semantic revisions. Retain the original contract and the chain of
validated steps. A change to an operation creates a new unchecked revision.

**Storage is a real constraint.** Today's [IrBlock](../../compiler/ir_block.nbl)
retains a mutable builder. Copying the builder, checking one copy and calling
`ir_reset` on the other can invalidate a checked result. An opaque wrapper
around that handle alone is unsound. Start by copying into private, immutable
snapshot storage with no exported writer or raw buffer handle. Bound the
snapshot lifetime and report exhaustion. If storage is reused, check owner
and generation on every access and retire on generation exhaustion. Raw
host buffer primitives remain trusted. The experiment avoids this issue by
storing only scalar values and nominal records by value.

Keep the verifier in its own file. Nabla opaque constructors are file scoped.
Elaboration, tactics, optimizers and lowering code belong outside that file.
All graph readers, including future deserializers, start unchecked. A printed
claim of validity has no authority.

## How a fact survives lowering

Suppose a guard establishes `0 <= i && i < len(a)`. A bounds check may be
removed only for the same index and storage with a still-valid length on
every incoming path. The checker must also establish that the view remains
live. Resetting the arena and allocating a new object at the same address
invalidates the old view even when its length matches.

1. Attach the range fact to the true edge and the relevant SSA values.
2. Track owner, generation and length dependencies. Invalidate facts on
   interfering effects, including unknown calls that can reach the owner.
3. At a join, require supporting evidence on every reachable predecessor,
   accounting for block argument substitution. A loop needs an invariant
   established on entry and preserved by every back edge.
4. Validate any proposed removal against those premises. Otherwise retain
   the runtime guard and its original failure path. Reject an unmet mandatory
   static obligation. Never silently assume an unknown fact.

Start with replayable local rules. A solver may suggest a witness. Only the
checker establishes the corresponding fact. Keep explicit unsafe assumptions
visible in the result. A later logical kernel can discharge richer claims.
A successful graph check alone establishes neither termination nor a theorem
about the source algorithm.

Checks can run independently over frozen revisions. Cache results against
their rules, inputs and dependencies, including callee summaries and target
semantics. Discard stale results before publication. Start synchronously.
No asynchronous runtime is needed to establish this interface.

## Experiment with today's Nabla

Run `./nabla test` from the checkout. For a single successful run use
`./nabla run tests/ir/design/demo.nbl`. The expected trace is `0A0B01`.
Inspect a failed attempt with `./nabla check tests/ir/design/forge.nbl`.

The [experiment](../../tests/ir/design/check.sh) restricts source expressions
to `x && put(byte)` and `x || put(byte)`. The target is a branch on x where
each arm returns a constant or writes a byte and returns zero. For this
grammar, all nonzero inputs choose the same path. The validator compares
both paths with their source obligations without invoking the lowerer.

| x | AND with A | OR with B |
| --- | --- | --- |
| Zero | Return 0 silently | Write B and return 0 |
| Nonzero | Write A and return 0 | Return 1 silently |

**Observed.** Both compiler generations compiled the [demo](../../tests/ir/design/demo.nbl)
and matched the [native trace](../../tests/ir/design/native.nbl) on zero,
negative and positive inputs. The source and target checkers rejected
out-of-range bytes. The [validator](../../tests/ir/design/validate.nbl)
rejected swapped arms, a different byte and a changed return value.
Nabla rejected passing unchecked source to lowering, passing a raw branch
to validation, executing a checked but unrelated branch (E020), and forging
the validated pair outside its defining file (E113).

**Limits.** This is a test of a small API and a restricted translation rule.
It assumes trusted module boundaries, compiler, validator, executor and host
runtime. Opaque constructors enforce the calling convention but cannot
establish that a checker is correct or prevent arbitrary code from writing
output itself. The prototype does not change `emit-ir`, generate LLVM, check
arbitrary CFGs or supply a formal proof.

## Alternatives and next experiment

A single unrestricted operation set would let semantic operations reach
codegen accidentally. Two separate graph libraries would duplicate edge,
dominance and diagnostic handling. Share those algorithms and restrict the
operations at each boundary. Reuse existing MLIR dialects when their semantics
fit. Decide whether to materialize a separate executable graph after testing
the first lowering against MLIR's control flow representation.

The next independently testable step is a verifier over a frozen snapshot
of one real scalar function. Give parameters numeric IDs. Check the return
operand as well as every instruction, including a function with no instructions.
Reject an unknown parameter, a forward use and an out-of-range return ID.
Reset the original builder and verify the frozen function still prints the
same text. Then add a diamond CFG and reject a use of a value defined on
only one predecessor. Keep the existing scalar interpreter as an oracle for
the common subset.

### References

- [Nabla contracts and trust](../language/contracts.md) and [logical foundations](foundations.md)
- [MLIR language reference](https://mlir.llvm.org/docs/LangRef/) for regions, blocks and SSA scope
- [MLIR dialect conversion](https://mlir.llvm.org/docs/DialectConversion/) for stage legality
- [LLVM language reference](https://llvm.org/docs/LangRef.html#add-instruction) for integer overflow flags
- [Alive2](https://github.com/AliveToolkit/alive2) for translation validation of LLVM transformations
