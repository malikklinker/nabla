# Build the library alongside the language

**Commitment.** Test every major abstraction with code a scientist or systems programmer would actually write. Make the same extension mechanisms available to third parties.

| Proposed layer | Programs that exercise the language |
| --- | --- |
| core | Option, Result, equality, iteration, reflection and proofs without mandatory heap allocation |
| std | Arena, dynamic array, hash map, parser, IO, structured tasks, testing, GPU and rendering |
| math | Algebra, topology, geometry, symbolic algebra, differentiation, linear algebra, units, statistics and solvers |

## A dimensional test

Represent dimensions by integral exponent vectors. Let Quantity(T,D) carry a scalar at runtime. A library multiplication instance adds dimensions, division subtracts them and addition requires matching dimensions. Check that distance divided by time infers velocity. Reject distance plus time. Nominal Energy and Torque wrappers keep distinct meanings even where dimensions coincide. Decide how units with offsets convert.

## A symbolic test

```nabla
let x: Symbol<Real>
simplify(sqrt(x²))                 // |x|
assuming x > 0 { simplify(sqrt(x²)) } // x
differentiate(x³ - 3x + 2, x)
```

Keep scoped assumptions attached to results. Provide explanations and, where available, independently checked certificates. An exploratory rewrite without evidence cannot authorize a verified optimization. Preserve the domain when cancelling factors in x/x. Extend the same typed expression to substitution, solving, integration, plotting and compilation with explicit representation choices.

## An abstract test

Model chain groups, boundary maps and the law that consecutive boundaries compose to zero. Use the law to justify the quotient in homology. Keep a mathematical object meaningful even when it has no executable representation. Compare an abstract vector space with a finite basis, concrete coordinate array and device buffer.

Explain which guarantees apply to each implementation. A proof of exact arithmetic does not establish a numerical error bound for a GPU reduction.
