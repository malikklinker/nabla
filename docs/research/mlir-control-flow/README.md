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

## Can direct readback distinguish the wrong calls?

**Measured.** Yes for this fixture. [validate.cpp](validate.cpp) checks one
entry against a separately selected row of the source table above. The
obligations come from the Nabla expressions, independently of the MLIR.
[check_direct.py](check_direct.py) edits text only to make controls.
The validator uses the stock [verifying parser](https://github.com/llvm/llvm-project/blob/llvmorg-19.1.7/mlir/include/mlir/IR/AsmState.h)
and typed operations. It follows the selected successor, binds its operands
to block arguments by SSA identity, and visits actual callees in order.
Only the external `n_put` has assumed behavior (append the low byte, return
zero). The comparison covers the entire ordered output and i64 result.

Run from the root after the setup above. This optional check also needs
C++17, `llvm-19-dev` and `libmlir-19-dev` with matching shared libraries.
Tested on Debian x86-64 at Nabla `67f8e87b85ac8c1b58ea6dde3b39a9e05332d8ea`
with the same tool versions as above.

```sh
dir=docs/research/mlir-control-flow
work=$(mktemp -d)
lib=$(llvm-config --libdir)
c++ $(llvm-config --cxxflags) "$dir/validate.cpp" -L"$lib" -Wl,-rpath,"$lib" \
  -lMLIR -l:libLLVM.so.19.1 -o "$work/validate"
"$work/validate" "$dir/branches.mlir" sequence sequence
python3 -B "$dir/check_direct.py" "$work/validate"
```

Arguments are file, source contract and entry symbol. Exit 0 means match,
1 means mismatch (try `both eager`), and 2 means invalid or outside scope.
All 13 candidates verified. Readback preceded lowering, then the harness
deliberately executed even the mismatches. All 117 selected CPU observations
agreed with the expected readbacks across the nine inputs.

| Control | At zero | At nonzero | Verdict |
| --- | --- | --- | --- |
| Three originals and AND with inverted test and exchanged edges | As above | As above | Match |
| Eager AND | A0 | A0 | Mismatch |
| Swapped AND with false skip value | A0 | 0 | Mismatch |
| AND join receives input predicate | 0 | A1 | Mismatch |
| AND omits write | 0 | 0 | Mismatch |
| AND returns 256 | 256 | A256 | Mismatch |
| OR writes A | A0 | 1 | Mismatch |
| OR receives original x in sequence | B0 | A1 | Mismatch |
| Repeat AND in sequence | B0 | AAB0 | Mismatch |
| Call OR on zero before AND on x | B0 | BA0 | Mismatch |

**Boundary.** Each path starts with zero or an arbitrary nonzero i64.
The latter can flow through calls and edges. Testing equality or inequality
against a known zero on the right needs no other bits. Using unknown bits
as output or a final result is outside scope. Other supported operations
are i1/i64 constants, i1 AND, zero extension from i1 to i64, direct unary
i64 calls, branches and return. A revisited block in one invocation, an
unsupported operation on a visited path or more than 64 operations per
path including callees stops the check.

The ill-typed edge above failed verification. Two additional verified
comparisons both got status 2. Signed `x > 0` agrees at 0 and 1 but loses
A at −7. Commuted `0 != x` preserves behavior and still falls outside the
rule. Extra silent helper calls can pass. Only observable writes and results
on the selected paths are compared. This assumes trusted fixtures, the
reader and the earlier execution assumptions. It covers neither IO failure
nor arbitrary MLIR and supplies no proof or general translation validator.

**Inference.** Direct readback catches mistakes in the emitted edges without
copying them into another graph. It still needs interpretation rules tied
to MLIR and a source contract. A [separate executable graph](../checked-ir.md)
could retain source identities and checked revisions across rewrites, but
checking it alone would miss a swap introduced when emitting MLIR. Neither
approach here binds a checked revision to the final executable. The choice
remains open. A next test could swap only the emitted edges after checking
a fixed source/target pair and compare which boundary reports the error.

### LLVM 19.1.7 primary sources

- [Control flow branches and successor operands](https://github.com/llvm/llvm-project/blob/llvmorg-19.1.7/mlir/include/mlir/Dialect/ControlFlow/IR/ControlFlowOps.td)
- [Integer comparisons and zero extension](https://github.com/llvm/llvm-project/blob/llvmorg-19.1.7/mlir/include/mlir/Dialect/Arith/IR/ArithOps.td)
- [Function calls and returns](https://github.com/llvm/llvm-project/blob/llvmorg-19.1.7/mlir/include/mlir/Dialect/Func/IR/FuncOps.td)
- [LLVM IR target](https://github.com/llvm/llvm-project/blob/llvmorg-19.1.7/mlir/docs/TargetLLVMIR.md)
