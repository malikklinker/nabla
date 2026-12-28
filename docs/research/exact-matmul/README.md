# Can stock MLIR tile a rectangle of exact dots?

**Measured.** Yes for these fixtures. The [serial loops](kernels.mlir)
and a signed `linalg.matmul` with a [stock tiling transform](tile.mlir)
returned the same 72 signed i128 cells as Python integers and the unchanged
[C++ pilot](../../../dot.cpp). This probes the product part of GEMM only.

## What is being preserved?

**Inferred.** Each cell (i, j) is one [validated dot](../../../SPEC.md)
of A's row i with B's column j. These examples supply compatible M×K and
K×N inputs, stable signed i32 values, 0 ≤ K ≤ 16 and separate private
destinations. Only final cells are observed. The memrefs, casts and
temporary storage belong to this fixture. Neither kernel checks its inputs.

Like [serial dot](../mlir/dot.mlir), extend both operands with sign before
multiplication. Every prefix has magnitude at most K × 2^62 ≤ 2^66,
so both the product and running sum are exact in i128. Unlike the
[four-term regrouping](../exact-dot-rewrite/README.md), the tiled loop
continues each cell's running sum in increasing K order across tiles.
Initialize C once to zero because matmul adds into its destination.
Resetting C for every K tile would lose earlier contributions.

For tile origins (r, c, p) stepping by (2, 3, 4), clip each extent to
the smaller of its step and its remaining dimension. These intervals
partition each axis. The three subviews start at A[r,p], B[p,c] and
C[r,c]. Within them (u, v, w) uses A[r+u,p+w] and B[p+w,c+v] to update
C[r+u,c+v]. Thus each cell sees every pair exactly once, including short
tiles. With K = 0 the zero fill remains. This argument relies on private
updates. For instance, filling an overlapping destination could destroy
inputs before the first product.

## Reproduce from the repository root

Use the [dot experiment's LLVM 19.1.7](../mlir/README.md) tools (Debian
`mlir-19-tools`), Python 3.10+ and a C++17 compiler with signed `__int128`
(default `g++`, override with `CXX`). No plugin or MLIR headers are needed.

```sh
export PATH="/usr/lib/llvm-19/bin:$PATH"
dir=docs/research/exact-matmul
mlir-opt --version
mlir-opt "$dir/kernels.mlir" \
  --transform-preload-library=transform-library-paths="$dir/tile.mlir" \
  --transform-interpreter --convert-linalg-to-loops
python3 -B "$dir/check.py"
```

**Measured** on Debian 13 x86-64, Python 3.12.14 and g++ 14.2.0.
In the loop dump, follow each clipped `affine.min` into the subviews
and both input loads into distinct `arith.extsi` operations. The named
op's explicit `cast_signed` produced two i32-to-i128 extensions before
`arith.muli` and `arith.addi` on i128. [check.py](check.py) checks for
three subviews to catch a missed match, expands strided metadata and
lowers the same loop dump for the CPU JIT. It prefills both outputs
with 2^70 to expose missed writes. The [byte probe](../exact-dot-rewrite/trace.mlir)
emits all 16 bytes per cell from each buffer in row order. Python checks
the entire alternating sequence (tag 0 serial, 1 tiled) and the pilot's
exit status and streams for every dot.

| M, K, N | Observed |
| --- | --- |
| 3, 7, 5 | All three axes have tails. Cell (2, 4) is −204. Omitting the last three products would give −188. |
| 5, 6, 2 and 2, 5, 4 | Inner tails of two and one. Last cells −675 and 87. |
| 2, 0, 3 | Six zero cells from empty dots. |
| 3, 16, 2 | Cell (2, 1) gets 2^64 entirely from the last four products. Its low 64 bits match zero. |
| 1, 16, 2 | 73786976294838206464 and −73786976260478468096. |
| 5, 5, 5 | First cell 66. Passing A twice to the tiled kernel alone gave 415. |

The square control keeps both arguments in bounds and changes only the
call. All 25 serial cells still matched A×B and all 25 tiled cells
matched the independently predicted A×A. Verification accepted both.

**Limits.** This trusts the fixture, observation order, IR round trip and
one CPU toolchain. The subview count cannot establish operand identity,
and matching examples cannot prove the transform correct. There is no
Nabla matrix API, general shape or layout rule, backend choice, timing
or GPU result here.

## Can the K tile run outermost?

**Measured.** Yes on the same toolchain. Run the optional comparison from
the repository root after setting PATH as above.

```sh
python3 -B docs/research/exact-matmul/schedules.py
```

[schedules.py](schedules.py) varies the stock `tile_using_for` in a temporary
copy of [tile.mlir](tile.mlir). Sizes are in logical **M, N, K** order.
The middle run isolates the size change before interchanging tiles.

| Sizes | Interchange | Observed outer loops and steps | Matching cell pairs |
| --- | --- | --- | --- |
| 2, 3, 4 | default | M 2 → N 3 → K 4 | 107 / 107 |
| 4, 2, 7 | default | M 4 → N 2 → K 7 | 107 / 107 |
| 4, 2, 7 | `[2, 0, 1]` | K 7 → M 4 → N 2 | 107 / 107 |

Each run repeats the seven A×B fixtures above, including six zero cells
at K = 0 and the high-bit cases. The eighth has **M = 5, K = 15, N = 7**.
Every axis has multiple tiles and a tail under both size choices. In the
last schedule the final tile starts at K = 14, M = 4, N = 6 and has
extent one on each axis. Python integers and the pilot agree on every
expected cell. For each run we compare all 214 ordered tag and signed
i128 records, including both outputs of each pair.

**Structural check.** For all 24 transforms we compare the printed
`@named` body and its affine maps with a separately written loop nest
printed by `mlir-opt` without transformation passes. This checks the
zero fill, dimension sources, nested bounds and steps, each
`min(step, dimension − origin)`, all three subview bases, offsets,
extents and strides, and the inner M, N, K loads and store. Two distinct
signed extensions feed the i128 product, which adds to the loaded C cell.
The JIT lowers the exact dump checked. As a spot check, translating
the K-first witness after the lowering passes in `jit` with
`mlir-translate --mlir-to-llvmir` showed both i32 loads feeding separate
`sext` instructions, then `mul i128`, `add i128` and `store i128` in
`@named`.

To inspect the last schedule separately, run the following from the root.

```sh
dir=docs/research/exact-matmul
lib=$(mktemp)
sed 's/tile_sizes .*/tile_sizes [4, 2, 7] interchange = [2, 0, 1]/' "$dir/tile.mlir" > "$lib"
mlir-opt "$dir/kernels.mlir" \
  --transform-preload-library=transform-library-paths="$lib" \
  --transform-interpreter --convert-linalg-to-loops
rm "$lib"
```

**Distinguishing controls.** Change only the K-first dump on the eighth
fixture. All three variants still verify and retain three subviews.
Each differs from the loop model. The serial stream stays exact and
the entire tiled stream matches a separate Python prediction of the bug.

| In-bounds change | Predicted effect | Changed cells out of 35 |
| --- | --- | --- |
| Start every B tile at column zero | Read column j mod 2 | 25 |
| Zero-extend A | Use each x modulo 2^32 | 35 |
| Clip K to min(7, remaining − 1) | Drop product 14 (zero-based) | 35 |

The column coefficients in B are (0, 1, 2, 3, 4, −2, −5). Repeating the
first two gives (0, 1, 0, 1, 0, 1, 0). Both sum to three, so every row
sum survives the indexing error. The total is 8624 in both runs, yet
cell (0, 2) changes from 464 to 576.

**Inferred.** The outer interchange changes when different cells are
visited. Each cell still sees increasing K after a single zero fill.
The same partition and prefix bound apply with the new steps. This
depends on stable inputs, independent destinations and observing only
final cells. Running K tiles concurrently against the same C without
synchronization could lose updates. A future schedule check should
separate allowed traversal changes from obligations on coverage,
input pairing, initialization and exact accumulation.

**Limits.** The model deliberately targets this printer and these
three nests. Even commuting the operands of the final add can fail
the comparison while preserving the cells. A mismatch needs inspection. It trusts the harness and downstream
lowering. These examples establish neither a general legality test nor
a choice of schedule for Nabla. A next independent check could trace
actual (i, j, k) visits on a small rectangle and compare the ordered
K sequence per cell, including products that happen to be zero.

## Can a dynamic guard reject a rectangle before the zero fill?

**Measured.** Yes for 14 rejected fixtures on the same Debian MLIR 19.1.7
CPU JIT. Both paths returned the expected status and preserved every
destination cell. The instrumented runs recorded no kernel entry, input
load, C read or C store on rejection. A control that restored C before
returning the same error produced six events per call.

Run the optional [guard check](guarded.py) from the root with the tools
above. To inspect the branch separately, translate the uninstrumented
wrapper and kernels together.

```sh
dir=docs/research/exact-matmul
python3 -B "$dir/guarded.py"
cat "$dir/kernels.mlir" "$dir/guarded.mlir" |
  mlir-opt --transform-preload-library=transform-library-paths="$dir/tile.mlir" \
    --transform-interpreter --convert-linalg-to-loops |
  mlir-opt --expand-strided-metadata --lower-affine --convert-scf-to-cf \
    --convert-to-llvm --reconcile-unrealized-casts |
  mlir-translate --mlir-to-llvmir
```

[The wrapper](guarded.mlir) reads six dimensions from valid rank-two
identity-layout memrefs. Inputs are stable and readable throughout, and
each call has its own private writable C. For A of shape M×Ka, B of
shape Kb×N and C of shape R×S, the fixture uses these outcomes in order.

| Condition | Status | Action |
| --- | --- | --- |
| Ka or Kb exceeds 16 | 2 | Skip both kernels |
| Ka differs from Kb, R differs from M, or S differs from N | 3 | Skip both kernels |
| Otherwise | 0 | Call either serial or tiled with K = Ka |

This borrows [dynamic dot](../mlir/README.md#dynamic-lengths) precedence.
For Ka = 16 and Kb = 17, checking equality first would return 3 instead
of 2. Only K has a dot length limit. In the translated `@guarded`, two
unsigned bounds and three equalities feed the branch before dispatch.
The failure edge goes straight to the status selects. All element
accesses, including the named kernel's fill, are inside the callees.
Hoisting that fill would overwrite C even on an inner mismatch.

**Observations.** Each shape runs with and without work probes. The caller
casts independently sized buffers to dynamic memrefs. Serial cell number
q in row order starts at 2^70 + q and its tiled counterpart at −(2^70 + q).
The caller reports status and all 16 bytes of every C cell after each
call. For the traced run the harness inserts records at kernel entry and
after each printed `memref.load` and `memref.store` in the transformed
kernels and wrapper, before adding the caller. It checks the site sequence
and compares the ordered event kinds and signed values against Python
loops for the serial and M2 N3 K4 traversals.

* Nine accepted shapes gave 58 cell pairs matching Python and the pilot.
  They include 3×7 by 7×5, M or N of 17, and K = 16 reaching 2^66.
  At (M, K, N) = (2, 0, 3) each path wrote six zeros with no input
  loads. With zero rows or columns, only kernel entry was observed.
  The valid dot [3, −2] with [2, 3] gave zero after four input loads
  per path.
* Ten mismatches include independently shorter and longer axes, a 5×2
  destination in place of 2×5, a wrong destination at K = 0 and a
  wrong width with zero rows. Four bound failures cover 16/17, 17/16
  and compatible 17/17 with empty and nonempty outputs.
* **In-bounds control.** Run this verifier-accepted variant only on
  1×17 by 17×1 with a 1×1 C. It read A[0,0] and B[0,0], saved C[0,0], filled
  C with zero, stored the product 2 and restored the sentinel before
  validation. Both runs returned 2 with unchanged cells. The extra
  three loads and three stores distinguish this variant from rejection
  without work. Neither kernel ran.

**Limits.** These are logical observations of a particular loop dump.
Probes can change optimization. Reading the first element of [3, 3]
twice gives the same input trace as reading both in order. The trace
cannot establish address identity or physical memory traffic.
The experiment trusts the printer, harness, lowering and supplied storage.
It establishes no aliasing, capacity, layout or general shape guarantee
and selects no Nabla semantics, API, ABI or production backend.
A next check could replay accepted and rejected shapes through one
dynamic caller with changing inputs and compare each call in order.

## Did every product reach its own cell exactly once?

**Measured.** The three stock schedules above each matched **1,222 product
visits and 122 zero fills** over nine calls. All three traversed the 525
products of the 5×15 by 15×7 witness in different orders. A control that
reversed just one operand kept every cell and each index's individual
visit count correct, yet mispaired 420 products.

Run the optional [visit check](visits.py) from the root with the same
Debian MLIR 19.1.7 tools, Python and C++ compiler.

```sh
export PATH="/usr/lib/llvm-19/bin:$PATH"
python3 -B docs/research/exact-matmul/visits.py
```

**How the observation works.** First check the stock `@named` dump against
the [existing loop model](schedules.py) to pin argument roles and the
straight-line signed multiply and update. Apply any control edit, then
probe the resulting fill, A load, B load, C load and C store. Each probe
uses the site's own memref and both index operands. In the CPU JIT,
`memref.extract_strided_metadata` supplies the offset and strides for
`offset + row × stride₀ + col × stride₁`. For these in-bounds subviews
of dense arguments the result identifies a logical element of its parent.

For each update join the four element numbers in role order. Independently
enumerate the Cartesian product of rows i, columns j and reduction indices
p in Python. Expect exactly one copy of each tuple

```text
(A load, B load, C read, C write) = (i*K+p, p*N+j, i*N+j, i*N+j)
```

Compare multisets per call, counting the initial fill of each cell
separately before any product. No tile sizes or order enter this oracle.
Run every case with and without probes and compare statuses and all
signed i128 cells with Python and the pilot on success, or with the
last snapshot on rejection.

**Why reuse C?** A single 5×7 destination goes through the following
pairs of inner lengths. The first call uses the odd witness. Extend A
with a zero column and B with a row of maximum i32 values for the third
call. Skipping its dispatch in the K-first wrapper preserved every status
and cell across the sequence, but lost 35 fills and 560 visits on call 3.

| Ka, Kb | Status | Tiled fills | Product visits |
| --- | --- | --- | --- |
| 15, 15 | 0 | 35 | 525 |
| 15, 16 | 3 | 0 | 0 |
| 16, 16 | 0 | 35 | 560 |
| 16, 17 | 2 | 0 | 0 |
| 0, 0 | 0 | 35 | 0 |

Separate calls cover (M, K, N) = (3, 7, 5), (0, 7, 5), (3, 7, 0)
and (1, 16, 2). The last reaches 2^66 and −73786976260478468096.

**In-bounds K-first controls.** On a second 5×15 by 15×7 input use
`A[i,p] = i−3` and `B[p,j] = (p mod 7) × (1 + floor(j/2))`.
All 35 cells stayed exact in every run. The check requires the full
predicted multiset for each edit. Extra copies count individually.

| Change | Missing | Extra |
| --- | ---: | ---: |
| Clip the last K tile to zero, omitting p = 14 | 35 | 0 |
| Start both input subviews at K origin zero for every tile | 280 | 280 |
| Reverse the local K index of A only | 420 | 420 |
| Reverse both local K indices together | 0 | 0 |
| Swap adjacent C columns on p = 14 for the read, write or both (three runs) | 30 each | 30 each |

Reversals use the clipped extent minus one minus the local index, so
singleton tails stay fixed. Reversing both inputs gave cell (0, 0) the
order 6…0, 13…7, 14. Swapping both C indices preserves even the agreement
of C read and write, while assigning products to the wrong cells.

**Inferred limits.** With stable inputs, private exact sums and the
existing K bound, any permutation has the same 2^66 magnitude bound
on every partial sum. This reasoning would fail for observable prefixes
or racing C updates. Coverage alone cannot check arithmetic. These probes
observe only logical visits in the instrumented `@named` on this CPU JIT.
They trust the fixture, argument bindings, printer, metadata and lowering.
They cannot certify the uninstrumented execution, physical traffic or work
elsewhere in the wrapper. This selects no Nabla semantics, layout, ABI
or lowering and gives no GPU result. An independent next check could
compare the same tuples after stock subview folding into base indices.

## Does a narrower exact product help?

**Measured.** Stock MLIR 19.1.7 narrows the two products in the serial
and tiled loops with one pass. Both kernels still produce the expected
signed i128 cells. On this x86-64 target the wide version already uses
one multiply per product. The narrow version adds a copy and a shift.

**Inferred.** Keep the same guard, stable signed i32 inputs, private C,
zero fill and increasing reduction order. Write m = −2^31 and h = 2^31−1.
The product lies in [m × h, m²]. Even m² = 2^62 fits signed i64, but it
exceeds the signed i63 maximum by one. Sign-extend both inputs before
multiplication and the product before addition. Each update then adds
the same integer to the same previous value. The bound of 2^66 for
a prefix of at most 16 terms still applies. The product bound alone
does not justify narrowing the sum.

Run from the repository root with the tools above plus Debian
`llvm-19` and a C linker driver (`cc`, override with `CC`).

```sh
export PATH="/usr/lib/llvm-19/bin:$PATH"
dir=docs/research/exact-matmul
python3 -B "$dir/widths.py"
# Optional Linux x86-64 glibc microbenchmark. Choose an available CPU.
taskset -c 2 python3 -B "$dir/width_timing.py"
```

[widths.py](widths.py) runs the existing stock M2 N3 K4 transform and
loop conversion on the kernels plus guard. It canonicalizes both copies,
running `--arith-int-narrowing=int-bitwidths-supported=32,64,128` first
on just one. The pass inserts truncations after the wide extensions.
Canonicalization folds each pair into one signed i32-to-i64 extension.
A printer-specific comparison checks the entire resulting module against
the baseline with only the two arithmetic sequences changed. The CPU
runs the stock pass output. The text edits supply the comparison model
and three deliberately wrong controls.

After verification and the same LLVM dialect conversions as the JIT,
`mlir-translate --mlir-to-llvmir`, `opt -O3` and `llc -O2 -filetype=obj`
produce a native object per variant. The harness separately compiles
the [dynamic caller](guarded.py) and links it with each inspected object.
This keeps the fixture dimensions and constants out of kernel optimization.
All four combinations of width and dispatch matched Python integers and
the pilot on 26 cells each. The eight accepted shapes include signed
extrema at K = 16, a 3×7 by 7×5 case with m² in the last corner update,
empty dots and zero rows or columns. Seven rejections preserved the
expected statuses and all 36 sentinels per combination. Those observations
cannot exclude reads or restored writes on rejection.

**Controls.** Run both dispatches on five nonempty shapes and compare
each entire 16-byte cell with a separate Python prediction. The following
rows use distinct calls on prefixes of five copies of m dotted with
`[m, m, h, h, 2]`. They do not trace the intermediate state of a call.

| K | Exact, both widths | Signed i63 product | Signed i64 sum | Zero-extended i64 product |
| --- | ---: | ---: | ---: | ---: |
| 1 | 2^62 | −2^62 | 2^62 | 2^62 |
| 2 | 2^63 | −2^63 | −2^63 | 2^63 |
| 5 | 0 | −2^64 | 0 | 3 × 2^64 |

The controls use unflagged modular MLIR operations. The sum control
truncates C or the loop argument, adds in i64 and sign-extends after
each step. Its low bits agree with the exact sum modulo 2^64, so the
last row masks the error seen at K = 2. Replacing a signed extension
with an unsigned one adds 2^64 for each negative product.

**Generated code.** Optimized LLVM has `mul nsw i128` versus
`mul nsw i64` then `sext i64 … to i128`. Both feed `add i128`.
The object disassembly shows the same difference in the serial kernel,
its inlined copy in the guard, and the tiled kernel. After two signed
loads the baseline uses one-operand `imulq` to obtain both halves directly
in RDX:RAX. The alternative uses two-operand `imulq`, `movq` and
`sarq $63` to construct the high half. Both use `addq` and `adcq`.
Both objects have 1,706 bytes of .text including alignment.

**Timing.** [width_timing.py](width_timing.py) measures repeated guarded
calls on warm dense rectangles, including initialization of C. The middle
shape has full tiles and the other two have tails on every axis.
Each process runs serial then tiled, warming each once. Linux `clock()`
measures process CPU time around a batch with about 12 million products.
The driver combines every status and checks it and all final cells against
Python outside the timer. Compilation, process startup and byte output are
excluded. Separate objects and no link-time optimization keep the calls
inside the timed loop.

On a shared Xeon Platinum 8573C VM, pinned to logical CPU 2, two runs
after other tests completed gave the following **narrow / wide** ratios.
Each run used 16 process pairs per shape, alternating which width ran
first. Entries give the median paired ratio [first, third quartiles].
Below one favors narrowing.

| M, K, N | Calls per batch | Kernel | Run 1 | Run 2 |
| --- | ---: | --- | --- | --- |
| 31, 7, 35 | 1579 | Serial | 1.124 [1.017, 1.164] | 1.096 [0.956, 1.207] |
| | | Tiled | 0.998 [0.937, 1.099] | 0.999 [0.952, 1.099] |
| 64, 16, 96 | 122 | Serial | 1.056 [0.941, 1.119] | 1.068 [0.982, 1.097] |
| | | Tiled | 0.951 [0.893, 1.072] | 0.999 [0.919, 1.031] |
| 127, 15, 131 | 48 | Serial | 0.987 [0.909, 1.041] | 0.945 [0.912, 1.112] |
| | | Tiled | 0.973 [0.881, 1.155] | 1.039 [0.909, 1.122] |

**Limits.** No consistent speedup emerged. The smallest serial case
looked slower and 11 of 12 interquartile ranges straddled one.
An exploratory run overlapping compiler tests was also noisy. These
samples describe one CPU toolchain and repeat use of the same buffers.
They cannot predict cold data, application workloads or GPU performance.
The experiment trusts the fixture, printer, stock lowering and host tools.
It changes no compiler behavior, API, ABI or layout assumptions. A next
test could compare the same two objects' instruction sequences on a
second native architecture with a widening multiply.
