# Programming during compilation

**Commitment.** Use ordinary Nabla control flow, data structures and functions at compile time. Keep generated code and assumptions inspectable.

```nabla
@derive(Debug, Equality)
type Particle { position: Vec3, mass: f64 }

comptime {
    for field in reflect(Particle).fields {
        report(field.name, field.type);
    }
}
```

**Proposal.** Implement derives as declaration generators. Expose syntax, elaborated expressions, proof goals and compiler IR through distinct APIs. Quotation constructs hygienic terms and splicing inserts checked values at the right stage. Recheck generated declarations and proofs. An equality derive on floats must distinguish machine comparison from logical equality.

Test a generator introducing a name already bound at its call site. Show expansion spans and reject escaped compile-time pointers. Record environment and file inputs for caching. Decide whether to forbid host IO by default and how to bound evaluation. A compile-time program may time out without changing what counts as a valid proof.

See the [hosted constant evaluator and layout queries](../../spec/comptime.md) for the implemented subset.
