# Can stock MLIR express the checked short-circuit examples?

**Measured.** Yes for the three [restricted examples](../checked-ir.md#the-first-contract)
on x86-64 Linux. All 27 comparisons matched. MLIR also verified and lowered
an eager AND that returned the right value on all nine inputs but wrote
an extra A at zero. This is a hand-written target for an optional experiment.
The compiler, scalar IR and checked-branch validator are unchanged.

## Observable contract

Use [Nabla's evaluation rules](../../../spec/README.md#current-rules) with
successful IO, staging off and signed i64 input. Only zero is false. Evaluate
left to right, skipping the right operand of false AND or true OR. A taken
[put](../../../bootstrap/runtime.h) writes its byte exactly once and returns
zero. Each cell gives the full result and the ordered bytes, with `""` for
silence.

| Source | x = 0 | x ≠ 0 |
| --- | --- | --- |
| `x && put(65)` | 0, `""` | 0, `A` |
| `x \|\| put(66)` | 0, `B` | 1, `""` |
| `(x && put(65)) \|\| put(66)` | 0, `B` | 0, `AB` |

[branches.mlir](branches.mlir) uses `arith.cmpi ne` against i64 zero.
The skip edge passes that i1 directly to the join, false for AND and true
for OR. Only the other edge calls `n_put`, compares its result with zero
and branches to the same block with the new predicate. `arith.extui` yields
0 or 1 at the return. The composition feeds the **result** of AND into OR.
Even at 42 that result is zero, so B follows A.

## Reproduce

Run from the repository root with the usual Nabla prerequisites and optional
matching LLVM tools on PATH. Tested at Nabla
`cdbf9c83829bf1071974d849b747980a9ba2d573` with Python 3.12.14, GCC 14.2.0
and Debian `mlir-19-tools` and `llvm-19` 1:19.1.7-3+b1
([upstream 19.1.7](https://github.com/llvm/llvm-project/commit/cd708029e0b2869e80abe31ddb175f7c35361f90)).

```sh
export PATH="/usr/lib/llvm-19/bin:$PATH"  # Debian package layout
dir=docs/research/mlir-control-flow
mlir-opt --version
mlir-opt "$dir/branches.mlir" -o /dev/null
mlir-opt "$dir/branches.mlir" --convert-to-llvm --reconcile-unrealized-casts |
  mlir-translate --mlir-to-llvmir
python3 "$dir/check.py"
```

1. **Structure.** Both joins verified. As a separate negative control, run
   the following in Bash with GNU sed. Passing an i64 to the i1 argument
   failed with `type mismatch for bb argument #0 of successor #1`.

   ```sh
   sed '0,/\^done(%p : i1)/s//^done(%zero : i64)/' "$dir/branches.mlir" |
     mlir-opt -o /dev/null
   ```

2. **Lowering.** The translated LLVM IR showed `icmp ne i64`, `br i1`, a
   conditional call, `phi i1` and `zext i1` in each short-circuit function.
   [check.py](check.py) repeats verification and translation, runs
   `llc -filetype=obj -relocation-model=pic` and links [driver.c](driver.c)
   with `cc` and the existing runtime.
3. **Execution.** The script reuses the functions from
   [native.nbl](../../../tests/ir/design/native.nbl) and
   [ordered.nbl](../../../tests/ir/design/ordered.nbl) in a temporary program
   with a new main. It runs `./nabla run`, checks the table above, then
   compares the CPU results with those native observations for 0, 1, 42,
   −7, −1, ±2³², −2⁶³ and 2⁶³−1. Each call prints its bytes followed by
   the full decimal result and LF. This encoding is unambiguous for A and B.
   Exit status alone would keep only eight bits.
4. **Behavioral counterexample.** In `eager`, the call precedes
   `arith.andi`. At zero the observed line was `A0\n` instead of `0\n`.
   The harness requires this disagreement. Correct types and edges leave
   the source obligation to skip the call unchecked.

   A second manual control replaced the branch in `both` with these lines.

   ```mlir
   %false = arith.constant false
   cf.cond_br %p, ^done(%false : i1), ^rhs
   ```

   This swapped the paths while keeping the direct result false. MLIR
   accepted it. The CPU wrote A at zero and stayed silent at 1 and −7,
   returning zero in all three cases. Simply swapping successors and
   forwarding `%p` would also change the nonzero result to 1.

These finite checks trust the harness, compilers, host ABI and shared runtime.
They do not establish equivalence for arbitrary graphs or cover IO failure
(status 74), other targets or automatic lowering from Nabla.

**Open question.** Can the validator check the emitted MLIR edges and calls
directly, or does it need a separate executable graph? As a next experiment,
read back just these two branch shapes and compare each path with its source
obligations before execution. Require rejection of the swapped branch above
even though both paths still return zero.

### LLVM 19.1.7 primary sources

- [Control flow branches and successor operands](https://github.com/llvm/llvm-project/blob/llvmorg-19.1.7/mlir/include/mlir/Dialect/ControlFlow/IR/ControlFlowOps.td)
- [Integer comparisons and zero extension](https://github.com/llvm/llvm-project/blob/llvmorg-19.1.7/mlir/include/mlir/Dialect/Arith/IR/ArithOps.td)
- [Function calls and returns](https://github.com/llvm/llvm-project/blob/llvmorg-19.1.7/mlir/include/mlir/Dialect/Func/IR/FuncOps.td)
- [LLVM IR target](https://github.com/llvm/llvm-project/blob/llvmorg-19.1.7/mlir/docs/TargetLLVMIR.md)
