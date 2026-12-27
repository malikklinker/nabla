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
mlir-opt "$dir/trace.mlir" -o /dev/null
python3 "$dir/boundaries.py"
python3 "$dir/pairs.py"
python3 "$dir/inspect_indices.py"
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

## Can the final sum hide a wrong boundary?

**Inferred.** Write S(k) for the ordered sum over [0, k). For this
particular four-term schedule, the j-th completed block must yield
S(min(4j, N)) for j = 1 through ceil(N/4). This includes the last short
block. Empty inputs have no boundaries and both functions return zero.

[boundaries.py](boundaries.py) instruments copies of the same two kernels
immediately before the serial and outer blocked yields. Each runs once on
the full input. Rerunning the blocked kernel on shorter inputs could change
its schedule and hide a misplaced pair. [trace.mlir](trace.mlir) uses the
CPU runner's host `putchar` to emit the exclusive end (one byte) followed
by all 16 bytes of the i128 value, least significant first. End zero marks
a separate return record for each kernel. These probes exist only in the
experiment. The rewrite still requires private intermediates.

The harness checks each serial prefix against Python integers and the
unchanged C++ pilot on that prefix, then compares the entire ordered list
of blocked endpoints and signed sums with the corresponding serial records.
It checks both returns separately. Each control must preserve the final
value, disagree at a boundary and produce exactly the predicted trace.

**Measured** with the tools above on x86-64 Linux. Stock MLIR verified,
lowered and ran all 25 inputs and three mutated kernels. The 22 original
cases plus the three inputs below matched at all 62 boundaries, covering
lengths 0–16 and tails of one, two and three terms. All controls verified
and passed the final comparison.

| Control | Expected boundaries | Observed boundaries | Both returns |
| --- | --- | --- | ---: |
| Swap blocks, N = 8 | (4, 2^63), (8, 0) | (4, −2^63), (8, 0) | 0 |
| Drop tail, N = 10 | (4, 10), (8, 36), (10, 36) | (4, 10), (8, 36) | 36 |
| Skip each block's first pair, N = 13 | (4, 6), (8, 28), (12, 45), (13, 45) | (4, 6), (8, 21), (12, 45), (13, 45) | 45 |

- Dot eight copies of m with `[m, m, 0, 0, h, h, 2, 0]`. Using `i xor 4`
  for both loads exchanges the two blocks. Their sums differ by 2^64,
  so even comparing the low 64 bits at every boundary would miss this.
- The last two products 9 and −9 cancel. Only the missing endpoint
  distinguishes the shortened trace.
- The skipped products are 0, 7, −7 and 0. Only the interior sum at
  end 8 differs. Checking just the first and last blocks would miss it.

**Limits.** Subtracting consecutive matching sums (starting at zero)
establishes each block's net contribution on that run. Equal contributions
can hide omissions within one block, and they cannot establish visit order
or coverage. Conversely, exchanging whole blocks can preserve the exact
final value for every input of that length while breaking this particular
prefix correspondence. This check imposes no new condition on other
schedules. These samples depend on the harness and one CPU toolchain.
They establish neither a general proof nor a performance result. No
optimization pass runs here.

## Can matching block sums hide missing or mismatched pairs?

**Measured.** Yes. Let m = −2^31 and use these eight elements per side.

```text
a = [3,  3, 2, 1, m, m, m, m]
b = [5, -5, 4, 8, m, m, m, m]
```

The products start with 15, −15, 8 and 8. Each remaining product is
2^62. All five controls below verified, lowered and ran on the same
LLVM 19.1.7 CPU toolchain. Each produced **(4, 16), (8, 2^64 + 16)**
and returned **18446744073709551632**. All indices stayed in bounds.

| Change to the blocked kernel | Observed (a index, b index) |
| --- | --- |
| Start at max(base, 2) | First block contains only (2, 2), (3, 3) |
| Clamp both indices to min(i, 4) | Second block repeats (4, 4) four times |
| Clamp only a | Second block visits (4, 4), (4, 5), (4, 6), (4, 7) |
| Clamp only b | Second block visits (4, 4), (5, 4), (6, 4), (7, 4) |
| Use i xor 1 on both sides | Diagonal pairs in order 1, 0, 3, 2, 5, 4, 7, 6 |

[pairs.py](pairs.py) instruments the full-length module **after** each
mutation. It copies the SSA index operand from each `memref.load` into a
probe immediately after that load. Tags 17 and 18 identify a and b in
the existing record format. Recording the loop counter alone would miss
the last four controls.

For this schedule, expect (i, i) in increasing order starting at zero.
Interleave S(k) after each serial pair and after each completed block
in the blocked run, including a short tail. Check the entire event
sequence, including each endpoint and each function's separate return.
At N = 0 only the two zero returns occur. Python and the unchanged C++
pilot independently compute every prefix. The 22 original cases plus
the witness matched at 190 pairs per kernel, 55 block ends and all
returns. Each control had to differ from the scheduled trace and match
its predicted indices with every value record unchanged.

**Inferred.** The first four controls violate pair coverage. The last
preserves all eight disjoint contributions exactly once. It violates
this particular order but is valid for a private, exact reduction with
only the final sum observable under the preconditions above. Other
schedules need their own comparison rule.

### Inspecting the indices without execution

[inspect_indices.py](inspect_indices.py) verifies the uninstrumented
N = 8 kernels with `mlir-opt` and prints the submitted MLIR and diffs
for manual inspection. Follow the two `scf.for` bounds and both load
operands. In the original, the outer step is four, the inner step is
one, and `arith.minui` clips the exclusive end to N. The two unconditional
loads use the same inner index directly. The interval argument above
therefore establishes ordered load coverage for this shape for every
allowed extent, independent of input values. The diffs show exactly
which lower bound or operand breaks that reasoning.

This inspection relies on the straight-line body and known bounds.
The script displays the differences and leaves the argument to the
reader. The dynamic probes observe MLIR load operands on specific runs.
They give no formal guarantee about lowering, physical memory accesses
or how the loaded values reach the product.

## Can both loads execute but only one reach the product?

**Measured.** Yes. Keep both loads and replace just `arith.extsi %y` with
`arith.extsi %x`. For m = −2^31 take the following inputs.

```text
a = [1, 2, 3, 4, m, m, m, m]
b = [3, 1, 7, 1, m, m, m, m]
```

All 44 events in the [pair experiment](pairs.py) still agree. Products
3, 2, 21, 4 become 1, 4, 9, 16. Both blocks end at the expected sums
30 and 2^64 + 30. Even observing each product would miss the substitution
on equal inputs. The two loads have distinct SSA identities in either run.

[readback.cpp](readback.cpp) uses the same optional
[verifying MLIR parser](../mlir-control-flow/README.md#can-direct-readback-distinguish-the-wrong-calls)
as the branch experiment. The [reader](readback.h) consumes the function in
operation order. It requires the two loops and clipped interval above,
one direct load from each argument at the inner index, two signed
extensions and plain i128 arithmetic. It compares actual SSA operands,
including the loop initializers, both carried arguments, yields and
return. Commuting the product or exchanging the two extensions is fine
if both loads and both extensions still contribute once.

Run from the root with the tools above plus matching Debian
`llvm-19-dev` and `libmlir-19-dev` (tested with 1:19.1.7-3+b1).

```sh
export PATH="/usr/lib/llvm-19/bin:$PATH"
dir=docs/research/exact-dot-rewrite
work=$(mktemp -d)
lib=$(llvm-config --libdir)
c++ $(llvm-config --cxxflags) "$dir/readback.cpp" -L"$lib" -Wl,-rpath,"$lib" \
  -lMLIR -l:libLLVM.so.19.1 -o "$work/readback"
"$work/readback" "$dir/blocked.mlir"
python3 -B "$dir/check_readback.py" "$work/readback"
```

[check_readback.py](check_readback.py) submits each specialized kernel to
the reader, then embeds that same text in the unprobed CPU test. All 22
original cases matched. The controls also verified and ran. Change only
the last two elements of b above to zero. The serial JIT, Python and
`dot.cpp` give H + 30 for H = 2^63. Each row below gives an observed
counterexample at that same extent, including all 128 bits.

| Changed edge | Blocked JIT result |
| --- | ---: |
| Use x twice at extension or its extension twice at multiply | 2H + 30 |
| Use y twice at extension or its extension twice at multiply | H + 60 |
| Start each inner loop with the outer sum | H + 60 |
| Add each product to the outer sum | 8 |
| Yield only the last product of each block | 4 |
| Add the block sum to zero or yield the block sum directly | H |
| Return the initial zero | 0 |

Eight of these ten controls also passed the full pair trace and unprobed
comparison on a masking input. Both x duplications use the original a and
b above. The other six use seven zeros followed by m on both sides. The
outer-yield and return controls run only without probes.

**Limits.** Exit 0 matches this shape. Exit 1 identifies a different SSA
edge. For example, initializing the inner loop with the outer sum **and**
combining its result with zero carries the prefix through exactly once.
This equivalent variant got exit 1 and returned H + 30. Exit 2 declines
an unsupported shape and 3 means parsing or verification failed.

Commuting the multiply matched.
Adding zero before the inner yield preserves the result but falls outside
the rule. Two other unsupported changes, zero-extending y and widening
after i32 multiplication, returned 30 − H and 30 respectively. Only the
distinguishing executions establish numerical mismatches here.

This trusts the fixtures, reader, harness and one CPU toolchain. It checks
neither arbitrary MLIR equivalence nor the connection from a checked
module to machine code.

## Does the checked kernel reach lowering?

**Measured.** A standalone match can go stale. [check_submission.py](check_submission.py)
first checks the original N = 8 specialization once. It then embeds either
that text or a changed copy in the complete CPU module. For each submission,
[check.py](check.py) runs this pipeline in one `mlir-opt` invocation.

```text
builtin.module(observe-blocked,convert-scf-to-cf,convert-to-llvm,reconcile-unrealized-casts)
```

The [observer](submission.cpp) looks up the top-level `@blocked` in the
verified `ModuleOp` and applies the same [reader](readback.h) to its SSA
values. It reports to stderr and leaves the module intact for the next
pass. There is no intervening print, reparse or replacement of the kernel.
Even a different edge or unsupported shape continues through lowering
for this experiment. The CPU runner consumes that invocation's stdout.

Use the standalone build above and the same LLVM 19 tools and headers.
The optional plugin resolves MLIR symbols from the host `mlir-opt` on
the tested Debian build. Only the plugin needs exceptions enabled to
stop a shape check locally and still run the numerical control.

```sh
c++ $(llvm-config --cxxflags) -fexceptions -fPIC -shared "$dir/submission.cpp" \
  -o "$work/submission.so"
python3 -B "$dir/check_submission.py" "$work/readback" "$work/submission.so"
```

Use the masking and distinguishing inputs from the preceding section.
With H = 2^63, Python integers, `dot.cpp` and the serial JIT agreed on
2H + 30 and H + 30 respectively. The harness checks the submitted verdict
and compares all 128 bits of both JIT results against their predictions.

| Edit after standalone match | At pipeline entry | Blocked, masked | Blocked, distinguishing |
| --- | --- | ---: | ---: |
| None | match | 2H + 30 | H + 30 |
| Rename `%wide_y` to `%rhs` | match | 2H + 30 | H + 30 |
| Extend `%x` instead of `%y` | different edge: extensions | 2H + 30 | 2H + 30 |
| Add zero before the inner yield | unsupported: scf.yield | 2H + 30 | H + 30 |

**Inferred.** The rename changes spelling alone. Duplicating x computes
the sum of its squares, which the mask hides. Adding zero preserves the
exact sum but introduces an operation where the reader expects a yield.
Only the distinguishing execution demonstrates a numerical error here.

**Limits.** This observes one function at pipeline entry. For example,
passing `%a` twice to an unchanged `@blocked` in `@main` leaves its
verdict unchanged but computes the same squares as the extension control.
The harness, call wiring, downstream passes and CPU toolchain remain
trusted. Two matches do not establish module identity, general equivalence
or a proof about machine code.

**Next test.** Check the call operands separately against the two globals
in this harness. Compare passing `%a` twice with swapping `%a` and `%b`,
which preserves the exact dot product.
