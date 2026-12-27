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

### Counterexamples for the checked pair

[These tests](../../tests/ir/design/counterexamples.nbl) supply checked
candidates directly, without importing the lowerer. Each row must fail
validation with `Invalid.WrongBranch`. An arm written as a number returns
that number silently. A letter writes that byte and returns zero.

| Source | Nonzero arm | Zero arm | Distinguishing input and observation |
| --- | --- | --- | --- |
| AND with A | 0 | 0 | At 1 the write disappears |
| AND with A | A | A | At 0 an eager write appears |
| OR with B | 1 | 0 | At 0 the write disappears |
| OR with B | 1 | A | At 0 the byte changes |
| OR with B | 42 | B | At 42 the trace agrees but the result must be 1 |

For `(x && put(65)) || put(66)`, expect `B` at zero and `AB` at −7,
both returning zero. A repeated write or `BA` also fails the byte comparison.
The [native program](../../tests/ir/design/ordered.nbl) and two composed
validated branches must both match. Scalar IR still rejects these calls
even when skipped. Separate compile failures cover an i64 in an Arm slot,
an Arm in an i64 result and an unhandled validation result.

### Replaying evidence

The same test validates two versions of AND, writing A and B. Crossing
either source with the other target must fail. After rebinding the target,
the saved pair still writes A and the new pair writes B. This checks the
by-value API. The prototype has no revision numbers or dependency cache.

The [scalar witness](../../tests/ir/reuse.nbl) uses one builder for three
successive bodies. All have one instruction and return `%0`. Their
[printed constants](../../tests/ir/reuse.expected) are 65, 66 and 65.
Consume each block before reset. A cached claim that `%0` equals 65 is
wrong for the middle body, even though the builder, count and ID match.

For a future revision checker, take evidence for function `f`, source
`s1`, target `t1` and dependency `d1`. Let `t1`, `t2` and `t3` correspond
to those three bodies. These are proposed replay fixtures. A miss requires
fresh checking and says nothing about whether the new translation is valid.

| Owner | Source | Target | Dependency | Reuse that evidence? |
| --- | --- | --- | --- | --- |
| f | s1 | t1 | d1 | Yes, unchanged control |
| g | s1 | t1 | d1 | No, different owner with the same local IDs |
| f | s2 | t1 | d1 | No, revised source even with identical text |
| f | s1 | t2 | d1 | No, changed constant |
| f | s1 | t3 | d1 | No, restored bytes in a later generation |
| f | s1 | t1 | d2 | No, changed dependency |

## Alternatives and next experiment

A single unrestricted operation set would let semantic operations reach
codegen accidentally. Two separate graph libraries would duplicate edge,
dominance and diagnostic handling. Share those algorithms and restrict the
operations at each boundary. Reuse existing MLIR dialects when their semantics
fit. Decide whether to materialize a separate executable graph after testing
the first lowering against MLIR's control flow representation.

### Frozen scalar experiment

The [probe](../../tests/ir/frozen/probe.nbl) accepts one fixed signature,
`probe(x: i64, y: i64) -> i64`. It uses the existing expression parser,
type checker and scalar lowerer. Before resetting the builder it copies up
to three instructions and the return by value. Larger bodies fail explicitly.
Parameter IDs 0 and 1 denote x and y, separate from numbered temporaries.
For example, `(y - x) * x + y` uses both kinds with matching ordinals.

The [verifier](../../tests/ir/frozen/verify.nbl) checks every live operand
against the definition count at its use. With zero instructions, returning
y is valid and returning temporary 0 fails. Only the verifier can construct
the checked snapshot. [Malformed candidates](../../tests/ir/frozen/reject.nbl)
exercise this boundary directly because the builder reader already aborts
on a forward reference.

Run `./nabla test` to compare both prints, before reset and after overwriting
all slots, with ordinary scalar IR. The [interpreter](../../tests/ir/check.py)
runs the second print against native results over 64 input pairs per body.
The fixed signature and capacity are test fixtures. This assumes a trusted
frontend and scalar decoder and makes no change to compiler storage.

The optional [direct MLIR experiment](scalar-mlir/README.md#can-the-checked-snapshot-supply-the-edges-directly)
consumes the same checked values before and after builder reuse. A swapped
subtraction passes verification but changes the full signed JIT result.

### Diamond dominance experiment

The [diamond verifier](../../tests/ir/diamond/verify.nbl) checks one frozen
four-block shape by value. Each block defines one `not.i64` result. The
matrix starts from this graph with fixed successors, definitions and arity.

```text
entry(%x, %y):
    %e = not.i64 %x
    cond_br %e, left(), right()
left():
    %l = not.i64 %e
    br join(%l)
right():
    %r = not.i64 %e
    br join(%r)
join(%a):
    %j = not.i64 %a
    ret %j
```

The verifier walks both paths before constructing a checked diamond.
Each edge can pass its own result. At the join, `%a` is available on both
paths. Replacing it with `%l` fails on the right path even though both
arms compute the same integer. Returning `%r` directly fails on the left.

Run `./nabla run tests/ir/diamond/dominance.nbl` for the
[matrix](../../tests/ir/diamond/dominance.nbl) of seven definitions at
eight use sites. It changes one use at a time and expects 28 acceptances
and 28 rejections. `./nabla test` also checks that constructing a checked
diamond outside the verifier fails with E113.

### Diamond execution experiment

Run `./nabla run tests/ir/diamond/paths.nbl` to compare two verified
diamonds with [native conditionals](../../tests/ir/diamond/native.nbl).
Both branch on y, taking the left arm for nonzero y. With `%e = !x`,
the left arm computes `!%e` and the right computes `!x`. Their results
always differ, so reversing the branch changes the first comparison.

| Diamond | Left edge passes | Right edge passes | Return |
| --- | --- | --- | --- |
| Local results | `!!x` | `!x` | `!%a` |
| Parameters | y | x | `%a` |

The [executor](../../tests/ir/diamond/execute.nbl) binds the selected
edge's operand to `%a`. Always forwarding the local result would lose
256 at `(256, 0)` and −7 at `(256, -7)` in the second diamond. The
[test](../../tests/ir/diamond/paths.nbl) compares full i64 results before
returning a process status. Both generations also reject executing an
unchecked diamond with E020. These examples assume the fixed shape,
verifier and native compiler. They exercise pure values only and check
neither a lowering pass nor effects.

### Selected-path writes

Run `./nabla run tests/ir/diamond/native_effects.nbl` and
`./nabla run tests/ir/diamond/effects.nbl`. The first five lines must agree.
With successful, unstaged IO each visited block writes one fixed byte in
the [executor](../../tests/ir/diamond/execute.nbl). Entry writes E, the
selected arm writes L or R, then the join writes J. The harness appends
the full decimal i64 return and LF. Process status alone loses high bits.

| Inputs (x, y) | Native and checked | Inverted control |
| --- | --- | --- |
| (256, 0) | ERJ256 | |
| (256, −7) | ELJ-7 | |
| (0, 4294967296) | ELJ4294967296 | |
| (0, 0) | ERJ0 | ELJ0 |
| (−7, −7) | ELJ-7 | ERJ-7 |

The [native conditional](../../tests/ir/diamond/native_effects.nbl) chooses
y on nonzero y and x otherwise. The [checked graph](../../tests/ir/diamond/effects.nbl)
branches on y and returns the join argument. Its last two **control** runs
branch on the entry result `!y` instead. Both graphs pass dominance checks.
Equal inputs hide the wrong edge in the return, but reveal it in the bytes.
`./nabla test` checks the exact lines in both generations, so writing both
arm bytes or moving J before the arm also fails.

These fixed writes belong to the experiment. The verifier still checks only
value availability. This assumes the same compiler and runtime for both
executions and covers neither IO failure nor translation to a backend.
The optional [checked diamond JIT](scalar-mlir/README.md#can-a-checked-diamond-supply-mlir-successor-operands)
emits these fixture graphs directly and changes one outgoing operand after
emission. A [source probe](scalar-mlir/README.md#can-source-supply-the-condition-and-both-edges)
derives the condition and successor operands from the native `choose`
function and three variations using the scalar lowerer.
See also the [handwritten MLIR short-circuit control](mlir-control-flow/README.md).

### References

- [Nabla contracts and trust](../language/contracts.md) and [logical foundations](foundations.md)
- [MLIR language reference](https://mlir.llvm.org/docs/LangRef/) for regions, blocks and SSA scope
- [MLIR dialect conversion](https://mlir.llvm.org/docs/DialectConversion/) for stage legality
- [LLVM language reference](https://llvm.org/docs/LangRef.html#add-instruction) for integer overflow flags
- [Alive2](https://github.com/AliveToolkit/alive2) for translation validation of LLVM transformations
