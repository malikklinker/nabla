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
or GPU result here. A next independent check could vary tile sizes on
the same inputs and compare the complete streams.
