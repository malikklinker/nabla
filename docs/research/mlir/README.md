# Can stock MLIR preserve the pilot's exact dot product?

**Measured.** Yes on x86-64 Linux with Debian `mlir-19-tools` 1:19.1.7-3+b1
([LLVM 19.1.7](https://github.com/llvm/llvm-project/releases/tag/llvmorg-19.1.7),
upstream commit `cd708029e0b2869e80abe31ddb175f7c35361f90`).
This [experiment](../../design.md#later-mlir-experiment) starts after the
[pilot](../../../SPEC.md) has validated both inputs and established equal
lengths. It assumes two readable, stable buffers. Parsing, error precedence
and decimal output stay with [dot.cpp](../../../dot.cpp).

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

Use Python 3.10+ and the matching tools on PATH. These Bash commands
assume the repository root and Debian's package layout.

```sh
export PATH="/usr/lib/llvm-19/bin:$PATH"
mlir-opt --version
mlir-opt docs/research/mlir/dot.mlir -o /dev/null
mlir-opt docs/research/mlir/dot.mlir --convert-scf-to-cf --convert-to-llvm \
  --reconcile-unrealized-casts | mlir-translate --mlir-to-llvmir
python3 docs/research/mlir/check.py
```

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

**Proposed next test.** Try two dynamic memrefs with a guard before the
loop. For lengths 2 and 3, check for shape mismatch and zero visits to the
loop body. For two equal lengths, reuse the same exact comparisons.

### LLVM 19.1.7 sources

- [Toy chapter 5](https://github.com/llvm/llvm-project/blob/llvmorg-19.1.7/mlir/docs/Tutorials/Toy/Ch-5.md) and [LLVM IR target](https://github.com/llvm/llvm-project/blob/llvmorg-19.1.7/mlir/docs/TargetLLVMIR.md)
- [Arith operations](https://github.com/llvm/llvm-project/blob/llvmorg-19.1.7/mlir/include/mlir/Dialect/Arith/IR/ArithOps.td) and [SCF loops](https://github.com/llvm/llvm-project/blob/llvmorg-19.1.7/mlir/include/mlir/Dialect/SCF/IR/SCFOps.td)
- [JIT runner entry point results](https://github.com/llvm/llvm-project/blob/llvmorg-19.1.7/mlir/lib/ExecutionEngine/JitRunner.cpp)
