# Mathematical meaning and systems control

**Nabla should let us express a computation mathematically, implement it
imperatively, and check the relationship between the two.**

A scientist should be able to compose functions, manipulate an equation and
choose a numerical method. The same person should be able to decide where
the buffers live, how long they live and which instructions run on a device.
Moving between those levels should preserve the assumptions that made the
original reasoning valid.

This is the design direction for Nabla. The [bootstrap specification](../spec/README.md)
describes what runs today. The [original brief](vision.md) records where we started.

## One example from equation to machine

The [dot product pilot](../SPEC.md) asks for the exact integer sum of pairwise
products. A caller can reason about that sum without knowing how the
implementation stores a partial result.

An implementer can use a loop with a mutable accumulator. After each step,
the accumulator must equal the exact sum over the prefix already visited.
For at most 16 signed 32-bit pairs, each product has magnitude at most 2^62
and every partial sum has magnitude at most 2^66. Widening before multiplying
and accumulating in a signed 128-bit integer suffices. A signed 64-bit
accumulator fails on just two pairs of minimum signed 32-bit integers.

The loop also has obligations the equation alone doesn't capture. The pilot
requires length validation before any element arithmetic. The accumulator is
private, so callers cannot observe its updates. A version that overwrites an
input through a shared view could produce the same number and still change
the caller's program.

A floating-point version needs its own contract. A parallel reduction may
change rounding. The programmer should be able to see which numerical
assumption authorizes that change.

## Principles

### Keep pure computation easy to compose

Functions should be ordinary values. A library should be able to compose,
specialize or differentiate a suitable function using its mathematical
definition. Preserve sharing when evaluating a pure expression is expensive.
An algebraic right to repeat work gives no reason to pay for it twice.

Distinguish a value from the work that produces it. In `square(read_integer())`,
the programmer requests one read. Substituting the call into both operands
of a multiplication requests two. The compiler can bind the result once and
then reason freely about the resulting integer under its arithmetic rules.

### Give systems programmers control over execution

Make allocation, layout, ownership, evaluation order and failure behavior
inspectable. Allow a pure interface to use private mutable state when the
implementation establishes that no observable mutation escapes. Account for
aliases, resource exhaustion and cleanup. If a scratch allocation can fail
where the specification guarantees success, hiding the buffer is insufficient.

Track termination separately from effects. Even a computation that touches
no external state can loop forever. Discarding it can turn a program that
never returns into one that does. Logical reduction needs stronger guarantees
than absence of IO.

### Let people supply what inference cannot discover

A programmer should be able to state a relationship between dimensions,
a resource requirement or a mathematical law even when automatic inference
cannot establish it. Infer common cases within predictable limits. For the
rest, show the outstanding claim, its assumptions and where it is needed.
Accept explicit evidence that an independent checker can validate.

Keep proof discovery outside the trusted checker. Erase evidence only when
execution cannot depend on its contents. A proof that addition is associative
may disappear while the implementation of addition still has to run.

### Build the language with the language

Give libraries room to define domain notation, operations, laws and lowering
rules. Before adding an intrinsic, show the smallest example that ordinary
Nabla cannot express, check or execute efficiently. An efficient machine
implementation can coexist with a library definition that explains its meaning.

Apply the same standard to the compiler. A replacement optimizer should be
able to propose a transformation. The checker should establish that the
result preserves the original contract. Use Nabla's own types to enforce
which stages may consume a result. For example, replacing
`x && put(65)` with zero preserves the result but loses the output when
`x` is nonzero. Both expressions type-check.

## What remains open

Strict left-to-right execution with explicit suspension is a candidate for
the language. [Call-by-push-value](https://www.cs.bham.ac.uk/~pbl/papers/holltlca.pdf) (CBPV) is a candidate for describing the
distinction between values and computations internally. Neither decision
requires exposing a particular sequencing syntax to users. Compare CBPV
with a simpler representation that gives each intermediate result a name
and records effects on operations.

The next experiment should compare three uses of the same function.
A pure argument may be shared, a read must happen exactly once, and a
failing argument must prevent the body from running. Check the result,
effect trace and failure path against a direct implementation. Inspect the
generated code for extra calls or allocations. Report those measurements
separately from evidence of semantic preservation.

See the [contracts](language/contracts.md), [foundations](research/foundations.md)
and [execution design](execution/compilation.md) for the underlying questions.
