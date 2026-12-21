# Writing mathematics and programs

**Proposal.** Use UTF-8 source, mathematical declarations and familiar blocks. Reserve `:=` for definitions. Distinguish immutable bindings from local mutation. Let an expression body and a returning block elaborate to the same function when their behavior agrees.

```nabla
square : ℤ → ℤ
square(x) := x²

pub pure fn square_int(x: Int) -> Int := x * x;

pub pure fn sum(xs: Slice<Int>) -> Int {
    var total = 0;
    for x in xs { total += x; }
    return total;
}
```

## Notation to exercise

```nabla
dot(a, b) := ∑(i ∈ 0..n) a[i] * b[i]
factorial(n) := ∏(i ∈ 1..=n) i
F(x) := ∫(t ∈ 0..x) exp(-t²)
sphere := { x ∈ ℝ³ | norm(x) = 1 }
abs(x: ℝ) := cases { x if x ≥ 0, -x otherwise }
A := [1, 2; 3, 4]
B := Aᵀ * A
H(C, n) := ker(C.∂(n)) / im(C.∂(n + 1))
```

The first example assumes a shared length n. The integral needs a defined orientation. The quotient requires evidence that the image lies in the kernel. Notation must preserve these obligations.

Try scoped declarations such as `infixr 80 ∘ := compose` and `infixl 60 ⊗ := tensor_product`. Treat sums as hygienic binders. Expose the resolved operation, precedence and implicit arguments. Diagnose conflicting imports before evaluating an expression.

Keep `xy` one identifier. Try numeric juxtaposition like `2π`, require explicit grouping for `1/2x` and test calls against products. Prefer contextual literals and explicit lossy conversions. Provide ASCII spellings such as `Real`, `forall`, `->`, `sum`, `transpose` and `compose`. The editor can expand LaTeX-style shortcuts such as `\partial`.

## Documents

Export the homology expression to both formats from the same resolved expression.

- Typst — `$ H_n(C) := (ker(partial_n)) / (im(partial_(n+1))) $`
- LaTeX — `H_n(C) := \frac{\ker(\partial_n)}{\operatorname{im}(\partial_{n+1})}`

Keep source spans for rendered subexpressions. Import a documented mathematical subset and ask about ambiguous symbols. Preserve the original on unsupported macros. A paper should be able to embed generated derivations, plots and numerical results with the source revision and assumptions used to produce them.
