# Types and implementations

**Commitment.** Named declarations introduce nominal identity. Aliases preserve it. Use `type` as the idiomatic general form. Specialized declarations can enforce additional policies.

```nabla
type Position { x: f64, y: f64 }
type Velocity { x: f64, y: f64 }
type PlanePoint := Position
type Vector<T: Type, N: Nat> { data: [T; N] }
type Sorted<T: Ordered, N: Nat> {
    data: [T; N],
    ordered: ∀ i j: Fin(N), i < j → data[i] ≤ data[j],
}
```

A function accepting Position accepts PlanePoint and rejects Velocity. Repeated applications of Vector to definitionally equal arguments denote the same type. For type-producing functions, investigate indexing identity by declaration site and parameters. Decide how anonymous records behave before exposing generative types.

**Proposal.** A dependent record can hold types, operations, data and laws referring to earlier fields. A struct checks concrete layout where required. A trait constrains interface declarations and resolution. Sums still need variant constructors. Every form obeys universe, safety, erasure and recursion rules.

```nabla
type Monoid<T: Type> {
    identity: T,
    combine: (T, T) -> T,
    associative: ∀ a b c: T,
        combine(combine(a,b),c) = combine(a,combine(b,c)),
    left: ∀ a: T, combine(identity,a) = a,
    right: ∀ a: T, combine(a,identity) = a,
}
```

An implementation constructs a value. Registration for implicit lookup is a separate operation. Try explicit selection first, then lexical selection, then a unique applicable instance. Reject ambiguous or cyclic searches and show the search trace.

`reduce([1,2,3,4], using Additive)` gives 10. Multiplicative gives 24. Both inhabit Monoid(Nat), so guessing would change the result. A plain Add instance provides no associativity proof.

**Open.** Which restrictions can library elaborators check? Which require kernel enforcement? Can users inspect the expanded dictionary arguments and runtime fields before accepting a generated implementation?
