# Contracts and trust

**Commitment.** Keep the statement of intent short enough to review independently of the algorithm. An agent can propose both. Review the specification first with a counterexample to a weak version.

```nabla
contract dot(n: Nat, a: Vector(Int,n), b: Vector(Int,n)) -> r: Int
    pure
    ensures r = ∑(i ∈ 0..n) a[i] * b[i]
```

Equal lengths alone admit an implementation that returns zero for every input. The equation excludes it on [2] and [3]. The [pilot](../../SPEC.md) separately constrains input widths, errors and accumulation. A floating-point variant needs its own numerical contract.

## Proposed review view

Show changed preconditions, postconditions, error sets, effects, termination, dependencies, axioms and unsafe operations. Report proof status per obligation, including unproved assumptions. List test coverage and benchmarks separately. A new precondition can silently exclude a hard case. Require a reviewer to see that change even if all proofs still check.

Expose contracts, implementations and outstanding goals through reflection. A generated proof must pass an independent checker. An unchecked tactic or raw pointer cannot introduce a theorem.

## Purity and termination

Infer private effects. Require visible public bounds such as `pure` or `effects { IO, Alloc }`. Local scratch mutation may stay pure if aliases, allocation failure and observable state cannot escape. Track callback effects through higher-order functions. Display the call chain introducing a forbidden effect.

Try structural descent first. For Euclid’s recursion from (a,b) to (b,a % b), a `decreases b` annotation requires proving the remainder smaller when b is positive. If inference fails, request evidence or explicit `partial`. An event loop can be partial. Keep unchecked recursion outside logical reduction. Purity alone does not imply termination.

## Equality and foundations

Explore a constructive dependent core with stratified universes. Keep kernel conversion distinct from a proposition `a = b`, a decidable comparison `a == b`, and an approximate relation with explicit tolerance. Syntax comparison, pointer identity and pointwise equality answer different questions. Test NaN, signed zero and extensionally equal functions. Decide which principles need explicit axioms and when proofs can be erased without changing runtime behavior.
