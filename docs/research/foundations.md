# Foundations experiment 1 — what can enter a proof?

**Proposed decision.** Prototype a total dependent core with nominal inductive declarations, dependent functions, equality and explicit computation types. Elaborate records to single-constructor inductives with projections. Keep typeclass search, tactics, CAS simplification and syntax expansion outside the kernel. Use Lean as an experimental checker. The bootstrap language and final checker remain open.

## A law as an ordinary field

Consider a fragment of a chain complex. Given maps upper and lower whose composite is zero, every element in the image of upper lies in the kernel of lower.

```nabla
type Fragment<A: Type> {
    zero: A,
    upper: A -> A,
    lower: A -> A,
    square: ∀ x: A, lower(upper(x)) = zero,
}
```

If y is in the image, unpack a witness x with upper(x) = y. Substitute and apply square(x). The proof consumes a field just as a generic algorithm consumes an operation. This fragment uses one carrier and no linearity. A full chain complex needs graded carriers and additive maps to construct quotient groups.

[Foundations.lean](lean/Foundations.lean) checks the proof for any universe level u. The result depends on the supplied law. Lean reports no axioms for the theorem. This is a conditional result about a record, with no claim about a compiled implementation.

## Why opacity alone is insufficient

Imagine allowing an unrestricted recursive definition of type Nat → False. Applying it to 0 gives a term of False by function application alone. Even a checker that never unfolds the definition would accept that term if it trusted the signature. From False every specification follows.

**Proposal for Nabla.** A partial function written as returning A should expose a computation returning A to logic, for example Comp(E,A), where E records possible effects including divergence. A computation of False may loop. There is no general conversion from Comp(E,A) to A. A termination argument alone does not remove IO, errors or unsafe dependencies.

State partial correctness as “for every successful execution, its result satisfies Q.” An infinite loop satisfies that statement vacuously. For a total contract also prove that every allowed input admits execution and every permitted maximal execution terminates successfully under the stated assumptions. A deterministic pure implementation can be linked to a total specification by proving evaluation yields the specified value. Show termination and failure freedom separately in review.

## Checked observations

Run `bash docs/research/lean/check.sh` with Lean **4.19.0** on PATH. No packages are needed. The harness expects [Reject.lean](lean/Reject.lean) to fail at five specific locations. Diagnostic positions are pinned to this version.

| Test | Observed | Implication for the prototype |
| --- | --- | --- |
| Dependent law and image witness | Accepted | Try records for both interfaces and laws |
| n + 0 versus 0 + n | Only the former closes by reflexivity for variable n. A lemma closes the latter. | Separate definitional reduction from theorem rewriting |
| Unrestricted recursion returning Nat under partial | Accepted | A program can be meaningful without totality evidence |
| A partial declaration returning False from Nat | Rejected because Lean could not establish nonemptiness | Check what enters the logical context |
| Same recursion as an ordinary definition | Termination check failed | Let users supply a measure or classify the computation as partial |
| Theorem using an unsafe fabrication | Rejected by the kernel | Track trusted dependencies transitively |
| Reflexivity on the terminating branch of a partial definition | Rejected | Runtime evaluation and kernel reduction differ |

The examples exercise Lean. They do not validate Nabla's proposed computation semantics.

## Alternatives and trusted rules

- **Lean 4.19.0** demonstrates opaque partial definitions with an inhabitance check. Its [kernel conversion code](https://github.com/leanprover/lean4/blob/v4.19.0/src/kernel/type_checker.cpp) treats proofs of definitionally equal propositions as interchangeable. This can simplify equality of records carrying laws.
- **Agda 2.7.0.1** supports [dependent records](https://github.com/agda/agda/blob/v2.7.0.1/doc/user-manual/language/record-types.lagda.rst) and documents a [NON_TERMINATING pragma](https://github.com/agda/agda/blob/v2.7.0.1/doc/user-manual/language/termination-checking.lagda.rst) that blocks reduction during type checking while allowing runtime computation. Its [safe mode](https://github.com/agda/agda/blob/v2.7.0.1/doc/user-manual/language/safe-agda.lagda.rst) restricts trust escapes. These are documentation observations. We did not run Agda.
- **Explicit computations** require more modeling work than opaque functions but let us discuss a run, its effects and its output separately. Start here because agents need meaningful contracts for imperative code.

Keep Type levels stratified. For the first experiment trust only checked declarations, universe constraints, positivity, eliminators, substitution and a specified conversion relation. Translate structural recursion to recursors and well-founded recursion to checked evidence. Record any additional axioms. Separately account for source elaboration, proof erasure, the compiler and hardware when claiming executable correctness.

**Topology question.** Decide whether ordinary equality proofs should be irrelevant before choosing how to represent paths. A proof-irrelevant equality cannot itself distinguish two loops with the same endpoints. An explicit path type carrying data can coexist with proposition-valued equality. Keep computational witnesses in data, especially when a program must recover an index or an inverse.

## Next discriminating test

Model a bounded search in two ways, as a total function returning an optional witness and as a possibly divergent computation. Check the successful-result theorem for both, then demand existence of an answer for an empty domain. The review summary must distinguish an explicit absence, a failure and divergence. Extend the model with a borrowed buffer before committing to ownership rules.
