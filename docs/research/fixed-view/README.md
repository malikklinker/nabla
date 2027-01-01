# Can a region hold a runtime-sized numerical window?

**Proposal.** Try one reservation, a complete fill and a reduction through
a fixed window. [kernel.nbl](kernel.nbl) is executable Nabla source. Given
five words and coefficients 1 and 2, it writes 1, 3, 5, 7, 9. The window
starting at 1 with length 3 sees 3, 5, 7, so the sum of squares is 83.
Moving the fill before window validation would introduce writes on failure.
Copying values when the window is created would miss the fill.

The [resource design](../../language/resources.md) separates a lifetime
from a storage choice. Here one caller supplies a fresh aligned payload.
Successful reservation fixes its word count for the entire region. A view
shares the elements and fixes its own origin and length. Only the scalar
result or an error crosses the region boundary. The [seven hosted
calls](../scalar-mlir/README.md#hosted-word-storage) retain their existing
resizable handle semantics. Even shrinking another copy of a hosted handle
could invalidate a previously checked index.

## Contract of this experiment

1. Evaluate the word count once. Reject a negative count or a count above
   2^60 − 1 as InvalidLayout before multiplying by eight. If the bytes
   exceed the supplied capacity, return Exhausted. Neither path constructs
   a numerical view or accesses elements. A zero-byte reservation succeeds
   even with zero payload capacity.
2. On success evaluate the window origin and length in order. Require
   0 ≤ origin ≤ extent and 0 ≤ length ≤ extent − origin before any fill.
   Otherwise return Bounds. Empty end windows are valid. A successful
   reservation remains observable even if this check fails.
3. Store once at each increasing word index. The loop starts at zero and
   steps by one while below the fixed extent. The step cannot overflow
   under the layout bound. Even an empty window still allows the full fill.
4. Visit the reduction in increasing counter order. Check each computed
   read index against the window length before loading. An invalid index
   returns Bounds after any preceding valid effects. A successful load at
   j reads word origin + j. The accumulator starts at the source seed.
5. All source scalar expressions, including those supplying dimensions,
   follow the [bootstrap i64 rules](../../../spec/README.md). The layout
   check applies to the resulting count. Two copies of −2^31 give −2^63
   here. The [exact dot](../../../SPEC.md) of that vector with itself
   gives +2^63. The [exact matmul](../exact-matmul/README.md) widening
   and length arguments do not apply to this wrapping reduction.

These choices describe a reversible test domain. For example, with 31
payload bytes, four requested words and a negative origin, the source's
two successive `try` calls report Exhausted first. A combined validation
that prioritized the origin would give Bounds. No language-wide error
priority or policy for empty allocations follows.

## Two paths from source

* Native compilation uses [words.nbl](words.nbl). Its two opaque records
  wrap [RegionSlice](../../../spec/regions.md) and private lengths. The
  caller budgets eight additional bytes for the marker and alignment,
  resets only between calls, and supplies a valid fresh arena at entry.
  Element access uses the checked byte operations. The underlying hosted
  arena can grow during reservation. No numerical operation resizes it.
  Native region cleanup runs on success and typed failure.
* [probe.nbl](probe.nbl) recognizes exactly the statement skeleton,
  signature, names and fixed text shown in the kernel. The real parser,
  type checker, scalar builder and MLIR printer process the allocation
  count, window arguments, fill value, seed, read index, update and final
  expression. Calls are disabled in these operands. The probe consumes
  each expression before builder reset, retaining only resolved scalar
  operands and advancing the SSA base. It publishes after checking the
  complete input. It assumes the supplied words module and recognizes
  its operations directly. It does not inspect arbitrary implementations.
* The stock path checks a single grant against `memref.dim` on caller
  storage. This models capacity failure without assuming that a lowered
  heap allocation reports failure. It constructs `memref.view` only on
  success and `memref.subview` only for a valid window. The complete fill
  becomes `scf.for`. The reduction uses `cf` edges to permit a failing
  read. Only the status and i64 result leave the function. The test
  driver uses 0 for success, 1 for InvalidLayout, 2 for Exhausted and
  3 for Bounds, with an unused zero payload on failure.

The accepted form has no way to copy, export, resize, rebind or pass a
view to a helper. Its numerical bindings never enter the scalar environment.
The native comparison library alone does not enforce general non-escape.
Its length getters read metadata, and valid element accesses through a
closed region rely on the existing stale checks. The stock path has no
general close operation. All descriptors are local to one call, with
no outstanding work when the caller reclaims storage.

## Reproduce

Run from the repository root with Python 3.10+, a C compiler and Debian
`mlir-19-tools` and `llvm-19`. No MLIR plugin or headers are needed.

```sh
export PATH="/usr/lib/llvm-19/bin:$PATH"
dir=docs/research/fixed-view
python3 -B "$dir/check.py"

# Inspect the second generation directly. Build beside the compiler modules.
work=$(mktemp -d)
cp compiler/*.nbl "$dir/probe.nbl" "$work/"
./nabla build "$work/probe.nbl" -o "$work/probe"
"$work/probe" < "$dir/kernel.nbl" | mlir-opt
```

**Measured** on x86-64 Linux with Debian LLVM 19.1.7, GCC 14.2 and Python
3.12.14. [check.py](check.py) builds the native program and probe with
both current generations via the existing pinned [build](../scalar-mlir/first.sh).
Each matched Python on **65 inputs × 4 sources** in native and stock CPU
execution, plain and instrumented. The CPU comparison runs both directly
and with canonicalization and CSE before lowering. The second source
changes all eight scalar positions, including a reverse traversal and
a recurrence compared with a Python weighted sum. Two others read j+1
and −j. The cases include empty and exact fits, one byte short, extreme
signed dimensions and values, an end window and a sum that wraps.

[Native observers](native.nbl) and separate probes inserted into the
actual MLIR record successful reservations, windows, stores and loads
in order. Load locations use the actual operand and the subview's
extracted offset and stride. [cpu.c](cpu.c) checks surrounding sentinels.
Each generation also rejected 23 changes to the restricted source with
empty stdout and five native attempts to cross type or opacity boundaries.
The original module matched the [positional model](reference.mlir) in
stock generic readback before passes. Both generations emitted identical
text for every source.

**Controls.** All three edits verified, differed from the positional
model and ran against separate predictions. For the five-word example
above, repeating window index zero changed 83 to 27. Storing the intercept
in place of the computed value changed 83 to 3. With intercept 12 and
slope zero, both edits kept 432. The first changed the load positions
from 1, 2, 3 to 1, 1, 1. The second kept the entire trace. Replacing the
seed's zero with the distinct loop-counter zero also preserved all
observations. Checking SSA identity catches both equal-value substitutions.

**Limits and next check.** This assumes trusted inputs, the fixed source
reader, native library, observers, tools and one host's calling convention.
The test payload has 0–256 bytes, zero offset, unit byte stride and
eight-byte alignment. Setup failure, arbitrary aliases, multiple grants,
concurrency and device lifetimes are outside the experiment. Probes can
change optimization and show logical accesses only. These finite comparisons
establish no general equivalence, security or performance result. No syntax,
ABI, allocator, exclusivity rule, lifetime algorithm, graph, trust boundary
or GPU contract is selected. Next, compare the same logical indices after
stock subview folding, including a nonzero origin with equal elements.
