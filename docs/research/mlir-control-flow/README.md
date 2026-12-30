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

## Can typed source drive a chain of validated branches?

**Measured.** On x86-64 Linux at base
`8d218de952304060e897973d88e9985fe118bfab`, both current compiler generations
produced identical MLIR for thirteen functions. The native executables,
`./nabla run` and stock MLIR CPU execution matched the independent Python
expectations on nine inputs each, including both i64 extrema. The optional
[check](check_chain.py) uses the same LLVM 19.1.7 tools and
[CPU build](check.py) as above, with GCC 14.2.0 and Python 3.12.14.

```sh
export PATH="/usr/lib/llvm-19/bin:$PATH"
dir=docs/research/mlir-control-flow
python3 -B "$dir/check_chain.py"
# To include the existing C++ reader, build validate.cpp as above and run
python3 -B "$dir/check_chain.py" --readback "$work/validate"
```

The [probe](chain.nbl) reads one standalone unary i64 expression function.
For example, this body writes ZZ followed by CR at zero, and ZZZ followed
by CR for any nonzero input. Both return zero.

```nabla
fn again(arg: i64) -> i64 :=
    (arg && put(90)) || put(comptime(45 + 45)) || put(90) || put(13);
```

To inspect one function independently, use the same temporary module
layout as the harness. Supply the external runtime declaration once.

```sh
set -eo pipefail
probe=$(mktemp -d)
cp -R compiler tests/ir/design "$probe/"
cp "$dir/chain_input.nbl" "$dir/chain.nbl" "$dir/emit_branch.nbl" "$probe/"
./nabla build "$probe/chain.nbl" -o "$probe/lower"
echo 'fn choose(arg: i64) -> i64 := (arg && put(65)) || put(66);' |
  "$probe/lower" > "$probe/function.mlir"
{ echo 'func.func private @n_put(i64) -> i64'; cat "$probe/function.mlir"; } | mlir-opt
```

The probe recognizes the header using the compiler scanner and bindings.
The real [expression parser and checker](../../../compiler/expressions.nbl)
supply the tree, including grouping, precedence, calls and folded integers.
Starting at the single parameter, each successive operation must be
`&&` or `||` with a right operand of `put` on a literal or folded byte.
For each operation the probe calls the existing
[checker](../../../tests/ir/design/contract.nbl),
[lowerer](../../../tests/ir/design/lower.nbl), branch checker and
[validator](../../../tests/ir/design/validate.nbl).
The [emitter](emit_branch.nbl) takes a `Validated` pair. It tests the previous
i64 result against zero, emits each arm in its own block and passes either
the skip constant or the result of `n_put` to a join argument. The helper
[build script](../scalar-mlir/first.sh) checks that passing a
[merely checked branch](unvalidated.nbl) fails with E020 in both generations.

**Controls.** The harness uses the original three expressions, every order of
three logical operators with bytes 0, 255 and LF, the repeated writes
above and a flat chain of 255 ORs. It compares raw bytes including the
full decimal return and LF. For a flat chain the first call's argument
reaches depth 256. Counting only binary operations would admit a 256th
OR that [native lowering](../../../compiler/lower.nbl) rejects. The probe
checks the existing depth bound on groups, calls and arguments too.
Both paths rejected four depth-257 cases, including one extra group
around the first call. Each probe rejection left stdout empty.

Eleven other rejected inputs included a late byte of 256 and
`x || put(1) && put(2)`. Flattening the latter would write 2 on nonzero x
even though the entire right operand should be skipped.

After validation, the harness changes the second test to reuse the original
input. MLIR still verifies. At −7 the CPU observations change as follows.

| Source | Original writes, result | Edited writes, result |
| --- | --- | --- |
| `(x && put(65)) \|\| put(66)` | AB, 0 | A, 1 |
| `x && put(0) && put(255) && put(10)` | 00 hex, 0 | 00 ff hex, 0 |

The original fixed table covered three contracts and detected the edited
sequence. It had no contract for the other ten functions. The per-operation validator cannot check the links between
operations. Staging hides partial output on rejection. A byte outside
0–255 gives status 2 with no diagnostic. Other unsupported forms can
report the end of input after the tree has been parsed. As before, execution
assumes successful unstaged IO, the shared frontend and runtime, and the
host toolchain. The normal `emit-ir` still rejects the effectful sequence
with E120. This experiment leaves general effects, IO failure, graph design
and backend selection open.

## Can the reader check composition from the typed source?

**Measured at base `50942b25912376a605d5797eed358d7762d0d6a7`.** With the
same tools and the `check_chain.py --readback` command above, both compiler
generations matched all 26 source paths before lowering. Each generation
also matched 117 native and stock MLIR CPU observations against the Python
oracle. The edited module still verified. Readback found exactly four
differences, and CPU replay of that module agreed on all nine inputs.

[Two probes](chain_input.nbl) share the frontend and byte checks. Before
emission, [obligations.nbl](obligations.nbl) walks the typed left operand
first, once starting false and once starting true. A taken call contributes
one byte and makes the next input false. Skipping it preserves truth.
These two cases suffice because no source operation can otherwise inspect
the parameter. The probe imports no branch lowerer, validator or emitter.

For an independent comparison on the single function above, use the same
`probe` directory and compiled reader.

```sh
cp "$dir/obligations.nbl" "$probe/"
./nabla build "$probe/obligations.nbl" -o "$probe/source"
echo 'fn choose(arg: i64) -> i64 := (arg && put(65)) || put(66);' |
  "$probe/source" > "$probe/expected"
{ echo 'func.func private @n_put(i64) -> i64'; cat "$probe/function.mlir"; } > "$probe/module.mlir"
"$work/validate" "$probe/module.mlir" --observe chain_choose > "$probe/actual"
diff -u "$probe/expected" "$probe/actual"
```

Each row lists decimal bytes followed by the signed i64 result. Here the
rows are `66 0` and `65 66 0`. Exit 0 in `--observe` mode means the reader
completed. The caller compares the rows. Exit 2 still declines invalid
or unsupported input. Only calls to `n_put` are allowed on visited paths
in this mode. The limit is 1,277 operations per path, counting the initial
zero, up to five operations for each of 255 steps, and the return.
The three named contracts retain their 64-operation limit and verdicts.

[The harness](check_chain.py) keeps the source rows fixed across edits.
It follows actual SSA values, successor operands and block arguments via
[the reader](validate.cpp) on the same file subsequently given to
`mlir-opt`. The independent Python table predicts both the source rows
and the raw output streams from executing the programs. It also specifies
the expected differences for the deliberately broken targets.

| Edit after branch validation | Affected input | Writes before → after (hex) | Result |
| --- | --- | --- | --- |
| Reuse x in sequence | nonzero | 41 42 → 41 | 0 → 1 |
| Reuse x in path0 | nonzero | 00 → 00 ff | 0 |
| Exchange the first two bytes in path7 | zero | 00 ff 0a → ff 00 0a | 0 |
| Change only the last byte of many | zero | 255 copies of 41 → 254 copies and 00 | 0 |

**Limit.** Reusing x for the second OR of `path6` (OR, OR, AND) also passed.
The first OR preserves the truth of x, so this stale operand changes neither
writes nor result. Direct readback checks the restricted observable contract
without another executable graph. It cannot certify operand provenance.
A separate graph could retain source identities but would still need a
check at emission. This experiment trusts the shared frontend, successful
IO, reader and toolchain as above. It does not bind the inspected file to
the executable or check arbitrary effects, unreachable operations or later
rewrites. An independent next check could replay an equivalent inverted
test with exchanged successors on a generated chain.

## Can a bounded source reduction use the existing checked expressions?

**Measured.** On x86-64 Linux at base
`c4879aa70b86a7eff32780c4ddf25c604964b99e`, the [loop probe](loop.nbl)
compiled this [native function](reduce.nbl) through five
[checked snapshots](../../../tests/ir/frozen/verify.nbl). Run the
[comparison](check_loop.py) from the root with the LLVM 19.1.7 PATH and
C++ reader build above, including a rebuild of `validate.cpp`.

```sh
python3 -B "$dir/check_loop.py" "$work/validate"
```

```nabla
fn reduce(x: i64, y: i64) -> i64 {
    y = y * (y < 17);
    while (y > 0) {
        x = x + y * y;
        y = y - 1;
    }
    return x;
}
```

**Contract.** For 1 ≤ y ≤ 16, add the sum of squares from y down to 1 to
x modulo 2^64, interpreted as signed i64. Otherwise return x. The input
guard belongs to this function. Negative y survives the multiplication
but fails the signed test. At each header x includes exactly the terms
already visited, and y is the next candidate. Using the decremented
counter for the square would already lose 1 at y = 1.

The probe recognizes the exact header, assignments to the two mutable
parameters in the order shown, one while and a final return. The compiler
[parser](../../../compiler/expressions.nbl) and type checker supply each
expression. The typed counter forms are restricted to `y * (y < L)`,
`y > B` and `y - D` with literal or folded L in 1…17, B in 0…16 and D
in 1…16. Thus positive counters start at most at 16 and decrease without
overflow, even if the last step crosses zero. All expressions must fit
the existing pure three-step scalar snapshot. Each passes through
`ir_expression`, `freeze`, `verify` and the [same adapter](../scalar-mlir/adapter.nbl)
before use as a private MLIR function. The probe emits only after checking
the complete input. Stock `cf.br` passes x and y together to the header,
and `cf.cond_br` uses the checked test on every visit.

**Evidence.** The harness runs the unchanged function and an observed
copy through the native frontend. The copy prepends a false-returning
observer with short-circuit OR to the condition. It records both signed
values before every test, including the last. These rows and the return
are fixed before MLIR emission. An independent Python calculation also
checks every row. A second source changes all five expressions to use a
folded limit of 9, stop at y ≤ 1, update x to y − 3x, subtract 2 from y
and return x + y.

`validate FILE --loop reduce` reads signed pairs on stdin. On verified
MLIR it follows the actual calls and branches, reads all incoming values
before rebinding block arguments, and reports the header pair on each visit
and the final result on one line per input. The original version counted
every two-argument transfer. See the correspondence check below. The reader
uses 64-bit APInt arithmetic, rejects overflow flags on visited arithmetic
and limits each path to 1,024 operations including leaf calls. The unary
checks still reject cycles.
The CPU build lowers the same file through stock LLVM tools.

Both compiler generations and `./nabla run` agreed with Python and readback
for 168 pairs per source, including signed extrema. CPU results matched
all 336 rows per generation. In the first source, INT64_MAX and 3 returned
−9223372036854775795. After emission, stock MLIR verified three edits.

| Edit to the first source's MLIR | Readback versus native | CPU replay |
| --- | --- | --- |
| Pass old x instead of updated x on the backedge | 128 changed traces | 128 changed results |
| Test y ≥ 0, adding a zero term | 152 changed traces | All results unchanged |
| Pass unchanged y on the backedge at (1, 1) | Path budget exhausted | Deliberately skipped |

**Limits.** The native [statement reader](../../../compiler/statements.nbl)
emits C as it parses. The probe recognizes a fixed statement shape separately.
Only expressions have checked snapshots. The loop edges are tested on the
emitted module, with no checked cyclic Nabla graph. The ordinary `emit-ir`
still rejects a block body with E120. This assumes trusted fixtures, the
shared frontend, successful observations, reader and host toolchain.
It establishes neither equivalence for all inputs nor preservation by
later passes. The [updated check](check_loop.py) repeats that comparison
after adding a forwarding block and running stock inlining.

## Can the native parser supply typed statements to stock cf?

**Measured at base `b6f8f54bf1abbccbb90e6683587c69a30eac3fb2`.** Both
generations captured the same three functions and emitted identical MLIR.
For each generation, all 504 sampled header traces and returns agreed with
native execution and independent Python arithmetic. Stock MLIR CPU execution
of the same module matched all returns. Tested on x86-64 Linux with LLVM
and MLIR 19.1.7, GCC 14.2.0 and Python 3.12.14.

Rebuild [validate.cpp](validate.cpp) as above. Run from the repo root.

```sh
export PATH="/usr/lib/llvm-19/bin:$PATH"
dir=docs/research/mlir-control-flow
python3 -B "$dir/statements.py" < "$dir/scan.nbl" > "$work/scan.mlir"
mlir-opt "$work/scan.mlir"
echo '1 1' | "$work/validate" "$work/scan.mlir" --header=0,1,2 scan
python3 -B "$dir/check_statements.py" "$work/validate"
python3 -B "$dir/check_loop.py" "$work/validate"
```

For [scan](scan.nbl), the row `1 1 0 2 0 2 2` consists of two visits
in `acc n total` order, then the return. After each step, `acc` includes
the current term and `total` includes that **updated** accumulator. Reading
all right-hand sides from the previous header would return 1 instead of 2.

### Capture and preconditions

The [bridge](capture.py) inserts [event calls](events.nbl) at checked,
unique source anchors in a temporary copy of the Nabla compiler. The
ordinary [function reader](../../../compiler/program.nbl), [statement
parser](../../../compiler/statements.nbl), lookup, type checks and native
lowering still run. The probe stages C privately and streams events to
its parent. The public command publishes MLIR only after the whole input
passes. Missing or ambiguous anchors stop the build. Changes in parser
behavior still require reviewing these hooks.

The parser reports the selected declaration's byte offset for each read
and assignment while its symbol slot is live. The native lowerer visits
the checked i64 tree in preorder before the next reset. The capture copies
the scalar facts and source offsets, retaining neither reusable arena IDs
nor spelling-based keys. The check includes two different declarations of
`delta` in successive scopes and multiple functions in one parser process.

The experiment accepts concrete two-parameter i64 functions with block
bodies. Straight-line statements can declare `var` and `let` locals and
update mutable bindings before, inside or after one while. There is one
final return. Expressions use literals, folded integers, reads, groups,
wrapping addition, subtraction, multiplication and comparisons. Calls,
defer, other control flow, logical operators and non-i64 values fall
outside the fragment. Inputs are raw functions, without module expansion.

The condition must be `counter > B`. The last reaching initialization
must be `seed * (seed < L)` with both reads of the same binding. The only
body write to the counter must subtract D from it. The literal or folded
bounds are 0 ≤ B ≤ 16, 1 ≤ L ≤ 17 and 1 ≤ D ≤ 16. A positive starting
value is at most 16. Each taken step decreases it without overflow, so
there are at most 16 iterations. This restriction leaves assignment order,
local names and the other expressions up to the source.

The [emitter](statements.py) keeps the latest SSA value for each binding.
The header carries the entire outer environment, including invariant
values. Branch arguments transfer simultaneously. An assignment updates
one binding immediately after its right-hand side. Body-local bindings
expire before the next header. The false edge sees the last tested state.
This bypasses the earlier two-input scalar snapshots for the experiment.
Production C, scalar IR, storage, bootstrap and runtime interfaces are
unchanged. Ordinary `./nabla emit-ir` still rejects a block body with E120.

### What counts as a header visit?

In this fragment the mapped block is the unique block ending with
`cf.cond_br` in the selected entry function. The reader requires a
non-entry block and an explicit permutation of its i64 arguments.
`--header=1,2,0` reads argument 1 first, then 2, then 0. The old
`--loop` command uses `0,1`. Forwarding and body arguments still bind
their actual incoming SSA values. Only transfers to the mapped block
produce observations. Ambiguous tests, recursive entry calls on a visited
path, invalid maps and exhausted budgets decline with status 2. Loop
rows are buffered across the batch so a late failure publishes none.

The [harness](check_statements.py) independently names source bindings
for a false-returning observer before each native condition, including
the final false test. It checks the unchanged and observed functions
through `./nabla run` and both generations against Python, then fixes
the native obligations before readback. Each function uses 168 pairs
including signed extrema, zero, one and multiple iterations and wraparound.
`sweep` decrements first and carries four values. `mix` uses a local
counter, a folded guard, stride two, repeated writes and five values.

| Control | Readback against source | Stock CPU |
| --- | --- | --- |
| Rotate header arguments and supply inverse map | All 504 matched | All matched |
| Forward scan state, then canonicalize | All 168 matched at each step | All matched |
| Forward both earlier reductions, then inline helpers | All 336 matched at each step | All matched |
| Read old acc when updating total | 128 changed traces | 128 changed results |
| Change sweep to include a zero term | 152 changed traces | All results unchanged |
| Stall scan at (1, 1) | 1,024-operation budget exhausted | Skipped |

**Limits.** A well-formed but wrong permutation can change the observed
state without changing execution. An equivalent stale operand may be
invisible. This checks sampled values at a supplied correspondence, with
no claim of exact operand provenance, general equivalence or preservation
through later passes. It assumes trusted sources, the shared frontend,
the private hooks, successful IO, reader and host tools. The budget may
also decline larger terminating examples. No compiler architecture or
trust decision follows. A next test could remove an invariant header
argument and check a separately supplied correspondence to its dominating
SSA definition.

## Can readback separate the visits of two nested loops?

**Measured at base `9169cd99f6906271c38eb8178390a0c59936546a`.** On x86-64
Linux with the same LLVM/MLIR 19.1.7, GCC 14.2.0 and Python 3.12.14,
both generations produced identical captures and MLIR. Per generation the
[comparison](check_nested.py) matched 450 ordered traces and full i64 returns
across native Nabla, Python, parsed MLIR and stock CPU execution. Rebuild
[validate.cpp](validate.cpp) as above, then run from the repository root.

```sh
dir=docs/research/mlir-control-flow
python3 -B "$dir/statements.py" < "$dir/grid.nbl" > "$work/grid.mlir"
mlir-opt "$work/grid.mlir"
echo '2 1' | "$work/validate" "$work/grid.mlir" --nested=0,1,2,3/0,1,2,3,4,5 grid
python3 -B "$dir/check_nested.py" "$work/validate"
```

### Source and observations

[grid](grid.nbl) reduces weighted row prefixes. Each dimension outside
1…16 contributes no iterations. For row i descending to 1 and column j
descending from n to 1, the updated prefix is
`i * (n + j) * (n - j + 1) / 2`. Add j times that prefix, then i times
the final prefix at row end. The Python oracle uses the closed form.
For (2, 1) the row contributions are 6 and 2. Using the old prefix in
the inner product would give 5 instead of 8. The inner and subsequent
outer declarations of `term` have distinct offsets and uses.

The second source, `triangle`, decrements the outer parameter first,
takes strides of two, derives a changing inner width and updates a
wrapping accumulator seeded by the other parameter. Its last inner
invocation can be empty after earlier nonempty invocations. Both sources
use the Cartesian square of 15 inputs including signed extrema, odd and
empty sizes, 16 and 17.

| Function | Outer state | Additional inner state | Outer visits | Inner visits |
| --- | --- | --- | ---: | ---: |
| grid | rows cols i total | j prefix | 1,515 | 8,686 |
| triangle | seed n acc | width k | 570 | 645 |

The existing temporary parser hooks report each while and block end.
[Capture](capture.py) now retains nested blocks and checks the same
counter rule at each depth. The inner guard must reach the loop from
within the outer body on every invocation. A decrement must be in the
counter's own body. An inner write to the outer counter could skip or
repeat that decrement and is rejected. Each invocation takes at most 16
steps. One outer loop and at most one inner loop are supported, with the
same straight-line statements and expression restrictions as above.
[Emission](statements.py) passes the live declaration environment in
parallel at each header. A loop exits with its last tested values, dropping
body locals. Outer slots keep their lexical order for constructing the
inner map even if the physical outer arguments are permuted.

### Correspondence and controls

In `--nested=OUTER/INNER`, each map lists physical i64 argument indices
in source observation order. Stock
[CFGLoopInfo](https://github.com/llvm/llvm-project/blob/llvmorg-19.1.7/mlir/include/mlir/Analysis/CFGLoopInfo.h)
must find a single natural loop containing one child. Each has a unique
outside predecessor, one latch and a conditional header as its sole
exiting block. The true edge stays inside. Other tests are unsupported.
An incoming edge from outside starts a fresh invocation. The latch
increments its iteration. Each visit writes depth (1 or 2), zero-based
invocation and iteration, then all mapped values. The final false test
counts, including the only visit of a zero-trip invocation. The return
ends the row.

Native observers independently name live bindings before each condition.
They and the instrumented CPU copy print depth and values. The harness
numbers visits using the source rule of one inner invocation per taken
outer iteration and compares the complete sequence against Python and
the reader. Both uninstrumented returns are checked too. On both sources,
independent rotations with inverse maps preserved every row. Keeping just
one stale map changed observations. A six-argument forwarding block on
the grid inner backedge and moving the outer header after the inner exit
also preserved all 225 rows. This requires passing every value unchanged
and preserving successors. Counting that forwarding block as another
visit would duplicate an inner step.

| Verified grid edit | Changed traces | Changed returns |
| --- | ---: | ---: |
| Include j = 0 | 130 | 0 |
| Use unsigned comparison for the column guard | 20 | 0 |
| Initialize prefix from the running total | 90 | 90 |
| Weight the previous prefix | 100 | 100 |

The unsigned comparison replaces a negative initial j with zero, preserving
both trip counts and results. The experiment checks source-state agreement
at supplied correspondences. Equal values can hide different provenance.
The reader rejects two tests with only one loop, malformed maps and a
stalled inner counter (8,192 operations per nested path, including calls).
The stalled batch starts with a terminating input and produces no rows.
It is never run on CPU. A late invalid source likewise publishes no MLIR.
The earlier single-loop budget stays at 1,024.

These samples assume trusted fixtures, successful IO, the shared frontend,
observer placement, reader and host tools. They establish no general
equivalence, performance or preservation through arbitrary rewrites.
Ordinary `emit-ir` still gives E120 for grid. A next experiment could
check a rewrite that removes an invariant inner argument by explicitly
mapping it to a dominating outer value.

## Does the selected arm supply the right state to the next step?

**Measured at base `8da36f0218cf9005a89392d4d4e474a2febca10f`.** Both
generations produced identical captures and stock MLIR for three sources.
The [harness](check_arms.py) checks 225 signed input pairs per function,
including both extrema, zero trips, one step, the 16-step limit and values
above it. Each generation matched all 675 ordered traces and returns on
x86-64 Linux with LLVM/MLIR 19.1.7, GCC 14.2.0 and Python 3.12.14.

Rebuild [validate.cpp](validate.cpp) as above and run from the repo root.

```sh
dir=docs/research/mlir-control-flow
python3 -B "$dir/statements.py" < "$dir/masked.nbl" > "$work/masked.mlir"
mlir-opt "$work/masked.mlir" -o /dev/null
echo '1 1' | "$work/validate" "$work/masked.mlir" --arms=0,1,2,3/0,1,2,3,4,5/0,1,2,3,4,5,6/1 masked
python3 -B "$dir/check_arms.py" "$work/validate"
```

### Contract and scope

One optional `if` with an optional `else` can appear in the innermost
of one or two bounded loops. The temporary hooks in [capture.py](capture.py)
observe the native parser entering the test, each block end and any
explicit else. Existing expression and declaration hooks supply the
checked i64 condition and resolved reads and writes. Both arms must be
straight-line, pure and fall through. Assigning any enclosing counter in
an arm is rejected, even if the other arm would restore it. This keeps
the guard and unconditional decrement argument above intact.

[Emission](statements.py) tests the i64 against zero. Each arm starts from
the same environment and sees its own writes in order. Only the selected
edge transfers values to the join. Every declaration in scope before the
test gets one join argument, including unchanged values. Arm locals end
at the edge. An absent else and an empty else have distinct captures and
both forward the original values.

[Masked](masked.nbl) reduces a rectangular grid with a triangular mask.
For each visited cell let s be +1 if j ≤ i and −1 otherwise. Increment
the row prefix by i(1 + sj), then add (s + ij) times the **new** prefix
to the total. The join observes the partial update by s times the prefix
before the common contribution. At (1, 1) the prefix and total at the
join are both 2 and the return is 4. Using the previous prefix inside
the true arm would return 2. Three bindings named `term` have separate
declaration offsets in the two arms and after the join.

For `ramp` and its omitted-else variant `skip`, start at seed. For each
descending positive n, put k = n − 1. Subtract seed times k when k is
nonzero, then subtract k², wrapping to signed i64. The native condition
is −k, exercising negative truth values. At (7, 1) the empty path must
join with delta zero. Taking the other arm also returns 7. Passing 7 as
delta instead of zero likewise returns 7 because its multiplier is zero.

### Observation and controls

`--arms=OUTER[/INNER]/JOIN/TRUE` supplies a permutation of physical
arguments in source order at each site. TRUE is 1 if the true successor
represents the source then arm and 0 if the false successor does.
CFGLoopInfo identifies the natural headers. The remaining conditional
must be in the innermost loop. Both straight-line paths must first meet
at the same two-predecessor block before the backedge. The reader follows
actual successors and incoming SSA operands. Rows interleave the following
events in execution order, followed by the full i64 return.

| Tag | Observation | masked | ramp and skip |
| --- | --- | --- | --- |
| 1 | Outer test, including final | rows cols i total | seed n total |
| 2 | Inner test, including final | rows cols i total j prefix | absent |
| 3 | Selected source arm | 1 then, 0 else | 1 then, 0 else |
| 4 | Join arguments | rows cols i total j prefix weight | seed n total delta |

The harness names the native bindings independently, checks their order
against captured declarations and compares with a Python recurrence.
Native and stock CPU runs include plain functions and copies with observers
at headers, arm entries and joins. Rotating all three layouts, inverting
the comparison, exchanging successors and forwarding seven values through
a new block preserved all 225 masked rows with inverse maps and TRUE=0.
This requires forwarding each corresponding value unchanged. Keeping the
old polarity or join permutation changed observations.

| Verified MLIR edit | Changed traces | Changed returns |
| --- | ---: | ---: |
| Read old prefix in masked then arm | 100 | 100 |
| Take ramp then arm for delta zero | 150 | 0 |
| Pass seed for delta on ramp false edge | 140 | 0 |

The reader declines malformed maps, coincident successors and a stalled
counter within 8,192 operations per path including calls. Neither a late
failed input pair nor a late failed source publishes partial output.
The stalled variant runs only in the reader. These samples assume trusted
fixtures, correct observer placement, successful IO and the same frontend
and host tools as above. They cannot establish general equivalence,
operand provenance or performance. The experiment changes no production
backend or trust boundary. Ordinary `./nabla emit-ir` still rejects masked
with E120. A next check could remove the invariant rows argument from the
join and explicitly map it to the dominating inner header value.

## Can a parsed loop reduce words from a real buffer?

**Measured at base `01975e1e593a568b949f410c76415c08962599a7`.** Both
generations produced identical captures and MLIR for [sum_words](sum_words.nbl)
and a second source that subtracts a suffix. Each generation matched all
90 full results and ordered read traces across native Nabla, Python and
stock CPU execution. The ordinary compiler, bootstrap, CLI and runtime
are unchanged.

Run from the root with the usual bootstrap tools, Python 3.10+ and
Debian `mlir-19-tools` and `llvm-19` on PATH. Tested on x86-64 Linux with
LLVM/MLIR 19.1.7, GCC 14.2.0 and Python 3.12.14. No C++ reader is needed.

```sh
set -eo pipefail
export PATH="/usr/lib/llvm-19/bin:$PATH"
dir=docs/research/mlir-control-flow
python3 -B "$dir/statements.py" --words < "$dir/sum_words.nbl" | mlir-opt
python3 -B "$dir/check_words.py"
```

### Supported source and storage premises

The optional `--words` mode of the [statement experiment](statements.py)
uses the same temporary native [parser hooks](capture.py), checked i64
trees and resolved declaration offsets as above. It also captures discarded
expression statements and runtime calls. The native resolver must select
an intrinsic, and the checked call node supplies the callee span and ordered
children. For one buffer the [checker](word_buffer.py) requires this whole
shape before emission, allowing grouping, folded literals and renaming.

* Each raw function takes four i64 word inputs and an i64 count n. An
  immutable local receives `bytes_new(32)`. Four `store64` statements use
  that binding at byte offsets 0, 8, 16 and 24 in order. Each value is
  any of the four word parameters.
* Initialize a mutable counter i to `n * (n < 5)` and an accumulator to
  zero. While `i > 0`, first add or subtract one `load64` from the same
  buffer at `(i - 1) * 8` or `(4 - i) * 8`, then decrement i by one.
  Return the accumulator. There are no other statements or calls.
* Positive counters start at most at four. Negative inputs survive the
  guard but fail the signed loop test. At the load, 1 ≤ i ≤ 4, so both
  indices lie in 0…3 and all eight bytes fit without arithmetic wrap.
  Changing the test to `i >= 0` could read at byte −8. The emitter
  rechecks the loop bound even for a modified capture.

The comparison assumes successful [hosted storage](../../../spec/storage.md)
allocation in a fresh process with enough free slots, successful IO, and
no external interference or subsequent observation of handle numbers,
buffer contents or slot consumption. Each native test process uses four
of eight slots. All words are initialized before any read. Under these
premises the little-endian store/load round trip preserves each i64, so
the experiment uses one private `memref.alloca` of type `memref<4xi64>`,
four stores and a load indexed by the captured expression before the
checked scale by eight. The allocation dominates the loop. No handle
passes through a scalar operand or crosses a target ABI boundary.

The check rejects external handles, aliases, resizing, extra writes or
reads, other calls, unaligned offsets, other index formulas and additional
control flow. A valid function followed by an excessive bound exits 1
with a diagnostic and empty stdout. This narrow rule does not model
arena slices, general aliasing or lifetimes, storage failures, or a
replacement for the runtime's process-lifetime buffers.

### Independent observations

The [harness](check_words.py) tests five vectors at both signed count
extrema, −1 and 0…5. For 1 ≤ n ≤ 4 the first source sums positions
n−1 down to 0. The second exchanges the first and last stored inputs
and subtracts positions 4−n through 3 from zero. Other counts give an
empty trace and zero. Python sums exact integers and takes the signed
residue modulo 2^64. For instance, the first two words INT64_MAX and
1 sum to INT64_MIN.

Each row compares the unmodified return, every (byte offset, signed word)
pair in order and the observed copy's return. A native wrapper records
the actual `load64` argument and value. The CPU observer uses the index
operand and result of the emitted `memref.load`, including after edits.
The [stock build](check.py) verifies, lowers through LLVM, runs `llc` and
links both versions with a C caller. These are logical reads in instrumented
copies. Instrumentation can affect optimization. The rows say nothing
about physical loads or speculation.

**Control.** Replacing only the sum's load index with zero still verified
and ran in bounds. It changed 15 traces. Six returns stayed equal, including
four sevens at n = 4, where both sums were 28 but the offsets changed
from 24, 16, 8, 0 to 0, 0, 0, 0. This comparison trusts the fixtures,
frontend, hooks, observers and host tools. It establishes no general
equivalence. A next independent check could permute the initialization
stores while keeping each offset paired with its original value.

## Can a parsed loop pair reads from two private buffers?

**Measured on base `cdb6ac6f13c1b561d59e84bd0b9a67cec48bd245`.** The same
`--words` path accepts [dot_words.nbl](dot_words.nbl). Both compiler
generations produced identical captures and MLIR. Per generation, 108
rows matched across native Nabla, independent Python arithmetic and
stock MLIR lowered to CPU code. Substituting the wrong buffer changed
24 traces and left 12 of those returns unchanged.

Use the same tools as the one-buffer experiment above (tested with
Debian LLVM/MLIR 19.1.7, GCC 14.2.0 and Python 3.12.14 on x86-64 Linux).
From the repository root run

```sh
set -eo pipefail
export PATH="/usr/lib/llvm-19/bin:$PATH"
dir=docs/research/mlir-control-flow
python3 -B "$dir/statements.py" --words < "$dir/dot_words.nbl" | mlir-opt
python3 -B "$dir/check_pairs.py"
python3 -B "$dir/check_words.py"
```

### Contract and limits

The [native parser events](capture.py) identify the eight i64 word
parameters, count and two immutable local declarations by source byte
offset. Each local gets its own `bytes_new(32)`. The [checker](word_buffer.py)
starts with the eight possible (declaration, byte offset) slots at
offsets 0, 8, 16 and 24 per buffer. Each of eight consecutive stores
must consume a remaining slot using a word parameter. This permits
interleaving and permutation while retaining the exact value at every
slot. The [emitter](statements.py) keeps source store order and maps
each declaration to a distinct dominating `memref.alloca`.

Use the same count guard, zero accumulator, signed test, unit decrement
and final return as above. The only update adds the product of two loads,
one per declaration in either order. Each independently uses index
`i - 1` or `4 - i`, scaled by eight. At either read, 1 ≤ i ≤ 4. After
each iteration the accumulator holds the signed residue modulo 2^64 of
the products from the pairs visited so far. Plain i64 `arith.muli` and
`arith.addi` wrap like [Nabla arithmetic](../../../spec/README.md).
For two pairs of −2^31 squared, this returns −2^63. The separate
[exact dot](../exact-dot-rewrite/README.md) and
[matrix](../exact-matmul/README.md) pilots widen i32 inputs to i128 and
give +2^63 for the same sum.

The one-buffer allocation and IO premises still apply. Each fresh native
process uses all eight available slots for two functions and their traced
copies. Both allocations per invocation must succeed, be fresh and have
no interference or later observation of handles, data or allocator state.
For example, a subsequent ninth allocation would fail in the native
process. Replacing the buffers by private stack storage would hide that
failure. This experiment makes no general alias, lifetime or ABI decision.

### Observations and counterexample

The [harness](check_pairs.py) also parses a variant that interleaves
stores, exchanges the first and last right-hand words and reads the
right suffix in ascending order before each matching left prefix read
in descending order. Six input vectors cover asymmetry, repetitions,
zeroes and signed extrema. Counts are both signed extrema, −1 and 0…5.
Only counts 1…4 read anything. Python wraps each product and addition.
A valid function followed by a duplicate-buffer read exits 1 with a
diagnostic and empty stdout. Other rejections cover missing, duplicate
and misaligned stores, changed bounds, extra calls and unsupported updates.

Each row includes the plain return, every ordered pair of (buffer tag,
byte offset, signed word) triples and the traced return. Tags 0 and 1
identify declarations in allocation order. Native instrumentation compares
the actual handle with both locals. The [CPU observer](check_words.py)
maps each actual load base to its allocation and records its index scaled
by eight and its result. The [stock build](check.py) verifies and lowers
both the plain and instrumented MLIR through LLVM and links a C caller.
The observations describe logical reads only. Instrumentation can change
optimization and says nothing about physical load order.

**Control.** Redirect only the second load of `dot_words` to the first
allocation. Stock MLIR verifies and runs this in-bounds edit. With eight
sevens and count four, both returns are 196. The first pair changes from
`(0, 24, 7), (1, 24, 7)` to `(0, 24, 7), (0, 24, 7)`. Comparing just
offsets and values would miss it too. These examples depend on the
frontend, capture hooks, observers and host tools. They establish no
general equivalence. A next independent check could compare these traces
with observations reconstructed from the stock MLIR parser after a
textual round trip that renames every SSA value.
