# When can the exact dot product be regrouped?

**Inferred.** For the [pilot](../../../SPEC.md), grouping consecutive
products into blocks of four preserves the exact final integer under the
conditions below. This is a hand-written [rewrite experiment](../../design.md),
with the [serial MLIR](../mlir/dot.mlir) as the before case and
[blocked.mlir](blocked.mlir) as the after case.

The pilot prescribes accumulation in index order. Both kernels visit pairs
in that order, but the second changes the addition tree. Their private
intermediate states differ. This comparison establishes final-value
equivalence only. It leaves the ordered reference and its requirements intact.

## Preconditions and argument

- Start **after** arity, syntax, range, length and shape checks succeed.
  Both buffers are readable and stable, with the same static length
  `0 ≤ N ≤ 16` and signed i32 elements. Validation order, errors and decimal
  output stay in [dot.cpp](../../../dot.cpp).
- Each product contributes exactly once. No observable intermediate sums,
  effects, traps or rounding may depend on the grouping. Sign-extend both
  inputs before multiplication and keep products, partial sums and combines
  exact. Floating-point reductions require separate rules.
- For each base `b = 0, 4, … < N`, start a fresh zero and accumulate the
  half-open interval `[b, min(b+4, N))`. After j inner steps the local sum
  covers precisely `[b, b+j)`. Adding it to the outer sum for `[0, b)`
  extends that prefix to the block end. These intervals partition the
  indices, including a last block of one to three terms when needed. At
  N = 0 the outer loop never runs and its initial zero is returned.

Each product has magnitude at most 2^62. By the triangle inequality any
subtotal over k distinct indices has magnitude at most k × 2^62. Thus every
local prefix fits within ±2^64 and every combine within ±2^66, even before
cancellation. This also covers any tree whose children represent disjoint
sets of indices. The positive bounds are attained by squaring −2^31 in
every pair, so a signed two's complement block needs 66 bits in the worst
case and the full sum needs 68. The i128 operations here therefore agree
with ordinary integer arithmetic, where addition is associative. The
[WGSL experiment](../wgsl-exact-dot/README.md) uses the same full bound
with three u32 words. No shader runs here.

## Why widening at the combine fails

Let m = −2^31 and h = 2^31 − 1. Two pairs (m, m) give 2^63. Each
product fits signed i64, but a wrapping i64 partial sum sign-extends to
−2^63. Truncating an exact block to 64 bits then sign-extending, as the
control does, has the same effect because addition modulo 2^64 commutes
with reduction to the low 64 bits.

Even a final answer that fits i64 is insufficient. Dot seven copies of m
with `[m, m, 0, 0, h, h, 2]`. The first block gives 2^63 and the tail
gives m × (2h + 2) = −2^63. Narrowing turns the first into −2^63 and
leaves the tail unchanged, so the wide combine returns −2^64 instead of
zero. Both results have identical low 64 bits.

## Reproduce from the repository root

Use Python 3.10+, a C++17 compiler supporting `__int128` (default `g++`,
override with `CXX`) and the optional Debian `mlir-19-tools` package.

```sh
export PATH="/usr/lib/llvm-19/bin:$PATH"
dir=docs/research/exact-dot-rewrite
mlir-opt --version
mlir-opt "$dir/blocked.mlir" -o /dev/null
mlir-opt "$dir/blocked.mlir" --convert-scf-to-cf --convert-to-llvm \
  --reconcile-unrealized-casts | mlir-translate --mlir-to-llvmir
python3 "$dir/check.py"
```

**Measured.** On Debian 13 x86-64, [LLVM 19.1.7](../mlir/README.md),
Python 3.12.14 and g++ 14.2.0, verification succeeded. The translated
function had two i32-to-i128 sign extensions, an i128 multiply, two i128
loop phis and two i128 additions. Verification alone also accepts the
incorrect controls.

[check.py](check.py) specializes both static extents, checks the unchanged
pilot's exit status and both streams against Python integers, then runs
the lowered functions together with `mlir-cpu-runner`. Comparisons use
all 128 bits inside the JIT. All 22 cases matched, including one seeded
case per length, both length-16 extrema and the three witnesses below.
Each mutation had to disagree with the exact result **and** produce its
predicted wrong value while the serial kernel still matched.

| Mutation | Input | Exact | Observed |
| --- | --- | ---: | ---: |
| Narrow each block | Two minima squared | 9223372036854775808 | −9223372036854775808 |
| Narrow each block | Seven-term cancellation | 0 | −18446744073709551616 |
| Skip incomplete block | Five ones dotted with [0, 0, 0, 0, 7] | 7 | 0 |

These samples rely on the harness and one CPU toolchain. They measure
neither speed nor a compiler pass. **Next test.** Compare every completed
block boundary with the corresponding serial prefix to catch misplaced
terms even when they cancel in the final sum.
