# Can stock MLIR preserve the pilot's exact dot product?

**Measured.** Yes on x86-64 Linux with Debian `mlir-19-tools` 1:19.1.7-3+b1
([LLVM 19.1.7](https://github.com/llvm/llvm-project/releases/tag/llvmorg-19.1.7),
upstream commit `cd708029e0b2869e80abe31ddb175f7c35361f90`).
The [fixed-length experiment](../../design.md#later-mlir-experiment) assumes
the [pilot](../../../SPEC.md) has already validated both inputs and established
equal lengths. The [dynamic experiment](#dynamic-lengths) checks the lengths
itself. Both assume readable, stable buffers. [dot.cpp](../../../dot.cpp)
still owns parsing, diagnostics and decimal output.

## Why widen?

**Inferred.** Each signed 32-bit input has magnitude at most 2^31. After
`k` iterations the private accumulator holds the sum of the first `k` products
in index order, with magnitude at most `k * 2^62`. It starts at zero, also
the result for empty inputs. At length 16 the positive bound 2^66 is attained
by squaring the minimum value in every pair. Signed 67 bits stop at 2^66 − 1,
so 68 signed bits suffice and are minimal for a single two's complement sum.

[dot.mlir](dot.mlir) uses the pilot's 128-bit width. Both `arith.extsi`
operations precede `arith.muli`. The product and loop-carried `arith.addi`
are already wide, so their modular results represent the exact signed values.
Widening an i32 product afterwards loses even `65536 * 65536`. A signed i64
sum fails on just two pairs of −2147483648.

## Reproduce

Use Python 3.10+, the matching MLIR tools on PATH and the pilot's C++17
compiler with signed `__int128` (default `g++`, or set `CXX`). Run from the
repository root. These optional checks assume Debian's package layout.

```sh
export PATH="/usr/lib/llvm-19/bin:$PATH"
mlir-opt --version
mlir-opt docs/research/mlir/dot.mlir -o /dev/null
mlir-opt docs/research/mlir/dot.mlir --convert-scf-to-cf --convert-to-llvm \
  --reconcile-unrealized-casts | mlir-translate --mlir-to-llvmir
mlir-opt docs/research/mlir/dynamic.mlir -o /dev/null
mlir-opt docs/research/mlir/dynamic.mlir --convert-scf-to-cf --convert-to-llvm \
  --reconcile-unrealized-casts | mlir-translate --mlir-to-llvmir
python3 docs/research/mlir/check.py
python3 docs/research/mlir/sequence.py
```

## Fixed lengths

1. **Verification.** `mlir-opt` accepted the fixed length 2 function. This
   checks IR structure and types. It cannot establish the numerical bound.
2. **Lowering.** The translated LLVM IR contained two `sext i32 … to i128`,
   `mul i128`, `add i128`, a loop `phi i128` and `ret i128`.
3. **Execution.** [check.py](check.py) substitutes each static memref extent,
   supplies constant inputs and runs the lowered module with
   `mlir-cpu-runner -e main -entry-point-result=i32`. The runner reports
   the equality bit after an i128 comparison with Python's exact sum.
   All 22 cases matched, including one seeded pair of vectors for every
   length 0–16. The two-minimum self-dot matched 9223372036854775808.
   At length 16 the extrema matched −73786976260478468096 and
   73786976294838206464. A deliberate comparison of the latter with zero
   returned false despite identical low 64 bits.

**Manual controls.** In a separate caller, passing a `memref<3xi32>` as
the second operand to the length 2 function failed verification with an
operand type mismatch. Changing only `arith.extsi %y` to `arith.extui %y`
verified but failed the two-minimum comparison on the JIT.

These examples exercise one CPU JIT and trust the toolchain and harness.
Other targets, floating point and Nabla compiler integration remain untested.
On a target lacking wide integers, multiword emulation could preserve the
domain. Restricting inputs to fit i64 would change the contract.

## Dynamic lengths

Can we reject mismatched inputs before either load or multiplication?
[dynamic.mlir](dynamic.mlir) takes two `memref<?xi32>` arguments. Each must
be a valid rank-one, contiguous, identity-layout buffer with a nonnegative
representable length and stable, readable i32 elements throughout the call,
even for lengths the pilot rejects. No malformed descriptors or input text
enter this test. In particular, only the pilot parses `1,2` and `2147483648`
and reports invalid input before considering shape.

**Inferred.** Two `memref.dim` operations supply the lengths. If either
exceeds 16, status 2 takes precedence over mismatch (3). The loop upper bound
is the left length only if both lengths are in range and equal, otherwise
zero. Both loads and the widened multiply are inside that loop. This gives
zero iterations on error and preserves the partial-sum argument on success.

**Measured** on base `67f8e87b85ac8c1b58ea6dde3b39a9e05332d8ea` with the
tools above, Python 3.12.14 and g++ 14.2.0. The translated LLVM IR selected
the bound before branching to the body containing the two loads, sign
extensions and i128 multiply. For each case the caller casts two independently
sized globals to dynamic memrefs and calls the same unspecialized function.
The harness checks the unchanged C++ pilot's exit status and both byte streams
against Python, then compares the JIT status and full i128 sum inside MLIR.
The runner returns −1 on disagreement, otherwise the loop visit count.

| Lengths | Status | Sum in fixture | Visits |
| --- | --- | --- | --- |
| Equal 0–16, all 22 cases above | 0 | Exact, including 2^63 and both 16-term extrema | N |
| 2/3, 3/2, 0/1, 1/0 | 3 | 0 | 0 |
| 16/17, 17/16, 17/17 | 2 | 0 | 0 |

The zero error sum is a placeholder. The pilot emits no stdout on error.
The loop carries an artificial counter incremented once alongside each
product. This measures logical body visits, with no claim about speculative
loads or physical instruction counts. The three results serve only this
experiment and define no backend ABI.

**Mutation control.** The check replaces `%valid` with `%bounded` only in
the loop guard. MLIR verified the change. For `[3, -2]` and `[2, 3, 7]` the
wrong loop stays in bounds and its two products cancel. Both versions give
status 3 and sum zero, but the mutant reports two visits instead of zero.
The check requires this difference. Running the mutant with a longer left
operand could read past the right buffer, so it runs only on this pair.

### Repeated calls

**Measured.** [sequence.py](sequence.py) checked 14 calls to one lowered
`@dynamic_dot` in a single CPU runner invocation. It repeats inputs after
different predecessors and changes values at fixed lengths. All statuses,
i128 sums and logical visit counts matched, including empty inputs, exact
cancellation, both length-16 extrema and status 2 for unequal lengths
when either exceeds 16. Each call uses the same Python and C++ checks
as above. The runner returns the last failing call number (one-based),
or zero on success.

Two in-memory mutations passed their isolated calls. Each joint replay
failed and a second replay confirmed the exact wrong triple.

- A sum saved by guarded loop bound survived an intervening mismatch.
  After the maximum self-dot and a 2/3 mismatch, the minimum dot returned
  2^35 instead of −2^66 + 2^35. Only the high bits differ.
- A shared counter reported 16 visits on the mismatch. The guard still
  skipped the body and the kernel returned status 3 and sum zero.

**Manual check.** The stale-sum mutation passed all 361 length pairs from
0 through 18 with every element set to −2^31. No positive loop bound
recurred. Appending 16/16 with the right elements changed to 2^31 − 1
exposed it on call 362. The unmodified kernel passed all 362 calls.

## LLVM 19.1.7 sources

- [MemRef dimensions, casts and loads](https://github.com/llvm/llvm-project/blob/llvmorg-19.1.7/mlir/include/mlir/Dialect/MemRef/IR/MemRefOps.td)
- [Toy chapter 5](https://github.com/llvm/llvm-project/blob/llvmorg-19.1.7/mlir/docs/Tutorials/Toy/Ch-5.md) and [LLVM IR target](https://github.com/llvm/llvm-project/blob/llvmorg-19.1.7/mlir/docs/TargetLLVMIR.md)
- [Arith operations](https://github.com/llvm/llvm-project/blob/llvmorg-19.1.7/mlir/include/mlir/Dialect/Arith/IR/ArithOps.td) and [SCF loops](https://github.com/llvm/llvm-project/blob/llvmorg-19.1.7/mlir/include/mlir/Dialect/SCF/IR/SCFOps.td)
- [JIT runner entry point results](https://github.com/llvm/llvm-project/blob/llvmorg-19.1.7/mlir/lib/ExecutionEngine/JitRunner.cpp)
