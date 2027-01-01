# Direct scalar emission from the compiler

Run from the repository root with the optional MLIR 19 tools on PATH.
Only readback, verification and execution need those tools.

```sh
set -eo pipefail
export PATH="/usr/lib/llvm-19/bin:$PATH"
./tools/emit-mlir examples/scalar.nbl | mlir-opt
python3 -B docs/research/scalar-mlir/check.py examples/scalar.nbl
python3 -B docs/research/scalar-mlir/check.py
```

[The internal command](../../../tools/emit-mlir) builds
[mlir_main](../../../compiler/mlir_main.nbl) with `./nabla build`. For
repeated use, build it once and pass that trusted executable before the
source path. The command runs the usual module loader and diagnostic
renderer, then publishes its temporary file only on success. Raw frontends
stream complete functions and can leave an earlier function on stdout
after a late error. Using a file avoids imposing the runtime's 64 MiB
staging limit on a whole unit.

[Program dispatch](../../../compiler/program.nbl) uses the same declaration
gate, signature reader and [expression-body lowering](../../../compiler/ir.nbl)
as `emit-ir`. The [printer](../../../compiler/mlir_print.nbl) consumes the
live block before the next reset. It emits stock `func`, `arith` and,
where needed, `cf` operations in an implicit module.
The internal `nabla_` prefix separates source functions such as `f` and
`_mlir_f` from runner-generated symbols. No executable entry convention is implied.
The native compiler builds this code but selects only C emission.

**Measured** on x86-64 Linux with Debian LLVM 19.1.7 and GCC 14.2.
Both generations emitted identical MLIR. The [check](check.py) compares
1,223 signed i64 results per generation with native execution and Python.
It adds imported [scalar examples](../../../examples/scalar.nbl) and
zero- and three-argument calls to the 1,216 cases below. Only the caller
and decimal observer are supplied by the harness. Redirecting the identity
return from x to y still verifies but changes 4294967296 to 0 at
(4294967296, 0). The native process status alone would miss that change.

## Does the parsed module preserve the scalar operands?

With a file argument, [check.py](check.py) runs `./nabla emit-ir` and
`tools/emit-mlir` on that file, including imports, using the second
generation. This needs only `mlir-opt` beyond the normal build tools.
Without arguments the full harness compares each generation's two outputs
for the same `direct.nbl` unit before adding any JIT caller. The separate
bridge execution still uses the smaller `corpus.nbl` unit.

`correspondence(ir, mlir)` takes the two complete outputs. The independent
[text bridge](bridge.py) resolves the scalar printer's named parameters by
position, numbered instructions by definition and the explicit return by
reference. Its direct mode adds the `nabla_` prefix and defines one shared
zero at function entry, even when unused. The reference uses its own SSA
names and never reads the direct printer's output.

Stock `mlir-opt --mlir-print-op-generic` parses and verifies each module
without transformation passes. Comparing the entire generic output from
the same tool lets MLIR number definitions and uses consistently under SSA
renaming. It checks function order, symbols, arities, widths, constants,
ordered operands, predicate and overflow properties, intermediate i1
helpers, extensions and the actual return. Extra operations, blocks and
attributes visible in readback also differ. Malformed scalar text, unknown
opcodes, units without functions and MLIR parser or verifier failures fail
the check. Only a difference **after** verification counts as a successful
mutation control.

**Measured** with MLIR 19.1.7. Both generations matched on 24 functions
covering all scalar instructions and arities 0, 1, 2, 3 and 250. The
250-argument subtraction is checked structurally only. Consistent SSA
renaming passed. All 16 edited modules verified and failed correspondence,
including reversed subtraction, redirected parameter and temporary returns,
unsigned comparison, inverted truth testing, sign extension and a different
predicate input. In `op4`, replacing the zero helper used by `!y` with the
earlier literal zero preserves every result while changing a definition
edge. Even exhaustive value comparisons would miss that substitution.

**Boundary.** This compares the two pre-optimization printer paths on
trusted, unchanged input and imports in separate runs. It relies on the
shared frontend and lowering, scalar printer, Python bridge and the stock
parser and generic printer. Source locations, comments and original SSA
spellings are outside the comparison. Shared lowering mistakes can pass.
Equivalent rewrites such as removing an unused zero can fail. This gives
no general source provenance, authority to retain or mutate an `IrBlock`,
proof of optimization equivalence or production trust.

## Checked scalar calls

`tools/emit-mlir` also accepts direct calls in expressions, including
initializers, assignments, conditions and returns. For example,

```nabla
fn diff(a: i64, b: i64) -> i64 := a - b;
fn shift(x: i64) -> i64 {
    let next = diff(x, 1);
    return next;
}
fn walk(x: i64, n: i64) -> i64 {
    while (n > 0) { x = diff(x, shift(n)); n = shift(n); }
    return x;
}
```

**Eligibility.** The loader flattens dependencies first into one scope.
The existing resolver and signature checks select the declaration, enforce
arity (0 through 250) and check argument types. Only the MLIR path marks
a completed monomorphic i64 signature with no hosted arena effect or
[storage call](#hosted-word-storage). Both
`:=` and a subset of the existing block forms qualify. The scalar lowerer
checks each expression, including skipped operands. User calls can only refer
to earlier marked declarations. The current signature stays unmarked
throughout its body, so a recursive call fails even under `0 &&`.

The [block parser](../../../compiler/statements.nbl) tracks whether every
statement is a `let`, a return or a braced conditional. Both arms count,
including constant-false and early-return arms. A nested block may fall
through to a later return. The existing exit check must cover every path
through the whole function. A bare root return remains outside the subset.
The [declaration gate](../../../compiler/program.nbl) marks the signature
only after scope checks, snapshot balance, unused-local checks and staged
output succeed. No loop, `var` or assignment qualifies, even a write to a
parameter. In the example, `walk` can call `shift`, but a later function
cannot call `walk`. A syntactic return after a loop cannot establish that
control will reach it.

**Evaluation.** The [lowerer](../../../compiler/ir_lower.nbl) visits each
argument once from left to right before defining the call result. A
logical left operand always runs. A call-free right operand retains the
same eager arithmetic because the supported operations are pure and
total. If the right subtree contains a checked call, the printer uses
[explicit branches](#short-circuit-calls) instead. Constant evaluation
and ordinary `emit-ir` still reject calls.

**Call records.** The MLIR-only record carries the resolved declaration start
and a slice of ordered operands in the same [builder](../../../compiler/ir_block.nbl).
The front reserves one 40-byte instruction slot per 64-byte expression
node. At the end, each call reserves 16 bytes per argument before visiting
nested arguments. Each argument root has only one parent, so these two
areas fit the existing 1 MiB buffer even at the tree limit. The printer
reads operands before reset and uses the same parameter and temporary
mapping as arithmetic. It emits `func.call @nabla_NAME` with one i64
result. No graph, additional runtime buffer or external declaration is
needed. The usual wrapper publishes only complete successful units.

**Checks.** Run `./nabla test` for the [boundary checks](../../../tests/ir/calls.py)
and `python3 -B docs/research/scalar-mlir/calls.py` for stock verification
and execution. The [generator](calls.py) builds imported functions, nested
calls and positional references for arities 0, 1, 2, 3, 5, 17 and 250.
With Debian MLIR 19.1.7 and GCC 14.2 on x86-64, both generations matched
complete raw generic readback and 320 signed results each against Python,
native execution and the stock CPU runner before and after canonicalization
and CSE. Wrong-target and reversed-operand edits at `test2(2, 5)` verified
but changed −17 to −7 and 3. Swapping two distinct equal-valued operands
at `test3(2, 5)` also verified and preserved −17. Raw readback detected
all three. These finite comparisons give no general equivalence, stack
or cost bound, or post-optimization mapping of call sites.

**Block callees.** Run `python3 -B docs/research/scalar-mlir/block_calls.py`.
The [check](block_calls.py) imports a chain mixing both body forms, reuses
a local spelling in sibling scopes and after a join, and calls a nested
conditional from a logical RHS. On Debian MLIR 19.1.7, both generations
matched the expected raw generic module and 192 signed results each
against Python, native execution and stock CPU execution before and after
canonicalization and CSE. Instrumenting the emitted helper entry separately
matched 64 gate traces per generation, including skipped invocations.

Redirecting `diff` to `Diff` or reversing its arguments changed `pick(2,1)`
from 2 to 4 or 0. The edits preserved results at `(2,0)` and `(2,2)`,
respectively. Swapping two equal subtraction results in `equal` preserved
zero. All three edits verified and differed in raw readback. This checks
specific call and control-flow edges, without inferring general purity,
termination or resource bounds.

## Short-circuit calls

`tools/emit-mlir` accepts `x && shift(y)` and `x || shift(y)` under the
[same callee restrictions](#checked-scalar-calls). Speculating
`0 && shift(y)` would run a skipped call. Even an acyclic helper chain
can double the work at each level.

**Lowering.** A depth-bounded scan of the checked right subtree looks
for `ExprMlirCall` or a supported hosted call, including under groups,
negation and other operators.
The normal walk still checks both operands in order, even under a
constant condition. A guard reserves the logical operation's existing
slot before building the right operand. The slot holds the left operand,
the right result number and the end of the right instruction range.
A nested guard can itself be that result, so using the last instruction
would be wrong. This is private to the optional printer and lasts only
until the next builder reset.

The printer compares the entire left i64 against zero. A `cf.cond_br`
enters the right range on true for AND and false for OR. The other edge
forwards that deciding i1 directly to the join. Only the taken range
evaluates the arguments and call. Its final block passes the right
nonzero test to the same join. The join widens its argument to i64
zero or one. Guard labels use the function-wide result number, separate
from statement labels. Neither path changes the lexical environment.

**Checks.** Run from the root with the MLIR 19 tools on PATH.

```sh
timeout 300 python3 -B docs/research/scalar-mlir/lazy.py
```

The [generator](lazy.py) exercises nested arguments, mixed chains, scoped
assignments, loop and branch conditions, returns and two skipped calls
each reaching 2^36 leaf calls if evaluated. On x86-64 Linux with Debian
MLIR 19.1.7 and GCC 14.2, both generations matched 384 signed results
each against independent Python formulas, native
execution and stock CPU execution before and after canonicalization
and CSE. Separately instrumented copies of the native source and raw
MLIR matched 1,112 leaf helper entries per generation by target and
ordered arguments. The optional frontend never accepts the added IO.

Raw generic readback for the two helpers, both branch polarities and
a nested two-argument call detected five verifying edits preserving the
sample result. Swapping the two equal-valued join results preserved even
the trace. A return using a right-only value failed stock dominance
verification. These are finite observations. They establish neither
a general equivalence nor a mapping of optimized calls. A next check
could track call sites through stock simplification of a constant guard.

## Hosted word storage

The optional MLIR frontend accepts direct `bytes_new`, `bytes_len`,
`bytes_resize`, `bytes_get`, `bytes_set`, `load64` and `store64` in scalar
expressions and as standalone call statements.
The existing resolver, arity and i64 checks apply before lowering.
A local hiding an intrinsic is a value. A similar spelling such as
`load64x` still needs a checked source declaration. Arbitrary discarded
expressions, cleanup and calls to effectful user functions remain excluded.
Ordinary `emit-ir` still rejects storage calls with E120.

The [lowerer](../../../compiler/ir_lower.nbl) recognizes the exact token of
a checked call and reuses the ordered argument slices and logical guards.
The [printer](../../../compiler/mlir_print.nbl) emits `func.call` to the
existing `@n_` symbols. Storage units keep the original three private
external declarations for allocation and word access. Only units that
use length, resize or byte access get the four additional declarations.
None has purity or speculation attributes. Link the whole unit and its
host to **one** instance of
[the runtime](../../../bootstrap/runtime.h). Its [existing contract](../../../spec/storage.md)
governs stable i64 handles, bounds, byte order, failures and exhaustion.
For example, allocating a private stack buffer for each call to
`sum_words` would lose the first handle's contents after return and
allow a ninth allocation. Even an unused load can abort. Hoisting
`load64(99, 0)` out of `0 && load64(99, 0)` would introduce a failure.

A resize through any copy of a handle affects all aliases. After shrinking
a nine-byte buffer to four and growing it back to nine, an unaligned
`load64(h, 1)` sees the three surviving bytes followed by five zeroes.
Reusing a previous load or moving it before the growth can change the
value or introduce E002. Argument effects run left to right before the
runtime checks the handle, then the size or index, then the byte value.
Allocation checks size before slot exhaustion.

The builder counts emitted storage calls across expression resets. The
magnitude grows on every call, including a skipped operand or either arm.
A change anywhere in a body prevents marking it as a checked callee.
A negative count requests the additional declarations without growing the
header or reducing instruction capacity.
No state is retained from individual expression trees. The publication
boundary remains `tools/emit-mlir`. A failing raw stream may lack the
final declarations.

Run `./nabla test` for [source and rejection checks](../../../tests/ir/storage.py).
For stock CPU execution, put MLIR and LLVM 19 tools on PATH, including
`mlir-opt`, `mlir-translate` and `llc`. The failure order check also uses
GNU `stdbuf`. Run from the root.

```sh
./tools/emit-mlir tests/ir/storage.nbl | mlir-opt
python3 -B docs/research/scalar-mlir/storage.py
```

The [harness](storage.py) combines the [typed cases](../../../tests/ir/storage.nbl)
with the original [sum](../mlir-control-flow/sum_words.nbl) and
[dot](../mlir-control-flow/dot_words.nbl). It compares status and both
streams with independent Python expectations in fresh processes.
Each process can make several calls, alternating between the host and
the emitted functions. On x86-64 Linux with Debian LLVM 19.1.7, both
generations matched 60 scenarios each in native execution, stock CPU
lowering and CPU lowering after canonicalization and CSE. A Python
bytearray models overlapping words across truncation and regrowth.
The ninth sum and fifth dot fail with E002. For 33 failures with prior
output, separate runs with unbuffered stdout checked the merged stream
order. Four verifying edits change the target, order or handle. Three
preserve the immediate result. For example, replacing `bytes_get(h, 0)`
on a fresh nine-byte buffer with `bytes_resize(h, 0)` also returns zero.
The next host length query distinguishes nine from zero.

These checks assume the hosted C calling convention and trusted tools.
They establish no general equivalence, GPU support or performance result.
Structured numerical storage and its ownership, shape, aliasing and
failure rules remain open. A next independent check could trace the
dynamic argument order of nested stores across loop backedges.

## Can the statement parser emit two returning arms directly?

Run the [source examples](../../../tests/ir/returns.nbl) and the separate
[readback and execution check](returns.py) with the tools above.

```sh
set -eo pipefail
./tools/emit-mlir tests/ir/returns.nbl | mlir-opt
python3 -B docs/research/scalar-mlir/returns.py
```

```nabla
fn route(flag: i64, left: i64, right: i64) -> i64 {
    if (flag) { return left; } else { return right; }
}
```

**Contract.** The optional MLIR command also accepts a block ending
in one `if` with an explicit `else`. Each arm ends with one direct
return or another [conditional](#pure-return-trees). Blocks can begin with
[immutable locals](#scoped-immutable-locals). All expressions
in this example satisfy the pure, total i64 rules of a scalar body. The
declaration, parameter, module and expression limits stay the same.
The [ordinary scalar command](../../../spec/scalar-ir.md)
still rejects this file with E120. The optional command retains that
expression-body diagnostic for unsupported block forms. Its help suggests
the common `:=` fallback.

**Lowering.** The normal [block parser](../../../compiler/statements.nbl)
dispatches conditions and returns to the selected output. For branches
that continue, see [local updates and joins](#local-updates-and-joins).
For loops see [pure while loops](#pure-while-loops). Cleanup remains excluded. [Scalar lowering](../../../compiler/ir_lower.nbl)
allows [checked calls](#checked-scalar-calls) and [hosted byte and word storage](#hosted-word-storage).
It rejects other intrinsics even in skipped operands and unreachable arms.
Eager logical arithmetic would be wrong for `0 && put(65)`. The native
evaluation skips the write.

Resolution and type checking happen on the original tree. A resolved
variable in these four examples denotes a parameter. Constants
are already folded. For example, the parameter named `put` in `mixed`
is an input. The parser records the resolved declaration start separately
from the use site. Scalar lowering copies the declaration span into each
parameter operand. The [printer](../../../compiler/mlir_print.nbl) uses its
unique spelling within that signature.

Each scalar block is printed before resetting the tree or builder. The
count of previous definitions gives subsequent results and helpers fresh
names. The entry compares the full condition with zero.
[Stock cf.cond_br](../mlir-control-flow/README.md#llvm-1917-primary-sources)
takes the first arm on nonzero, the second on zero. Each returns its own
value. No state crosses a join. This avoids retaining an executable graph
or depending on the earlier temporary parser hooks. The raw frontend
stages one conditional function until both arms succeed. The wrapper
still buffers the entire unit. The [standard tests](../../../tests/ir/mlir.py)
exercise late failures both ways and a second `if` after an omitted `else`.

**Measured** on x86-64 Linux with Debian LLVM 19.1.7 and GCC 14.2.
Both generations emitted identical functions. Generic readback matched
an [independently written module](returns.mlir) for all four functions,
including the branch input, ordered successors, operand positions and
both return edges. Before adding a caller, this comparison also sees
the untaken arm of the constant condition. Per generation, 641 full
signed results matched native execution, stock MLIR CPU execution and
Python formulas. These cover all 512 triples from eight values, two
64-pair computations and one zero-argument function. For example,
`route(2, 4294967296, 0)` returns 4294967296 despite a clear low bit
in the condition.

Six edits verified, differed in readback and changed CPU results while
preserving the low byte. They swapped successors, inverted the predicate,
tested another argument, redirected each parameter return and replaced
a computed return with a parameter. The scalar correspondence check
above cannot inspect a block body. Even for `:=`, reversing subtraction
operands inside a temporary copy of the shared builder passed that
check. At (4294967296, 0), both scalar subtraction and conditional
`distance` then returned −4294967296 instead of +4294967296. The source
formulas distinguish that error independently of either printer.

These are fixture comparisons on one host. They assume trusted input,
the reference module, harness, compiler and stock tools. They establish
no general equivalence, optimized-code provenance, ABI or backend choice.

## Pure return trees

```nabla
fn choose(x: i64, y: i64, flag: i64) -> i64 {
    if (flag) {
        if (x < y) { return y - x; } else { return x - y; }
    } else {
        if (x && y) { return x * y; } else { return 0; }
    }
}
```

In a return tree each braced arm ends with a return or a complete conditional.
The shared parser checks both subtrees even for constant conditions.
Its block depth limit remains 256 below the function body. A bare return
at the root, an unbraced `else if`, a missing return or a statement
after a guaranteed exit is outside this optional subset. No branch in this
example rejoins its sibling.

The parser passes two counters by value. Each scalar expression reserves
its instruction count for temporaries and their private helpers. It also
advances a separate expression number for branch labels and tests, even
when a parameter condition emits no scalar instruction. A split keeps
its own number for both labels. The false subtree starts with the counters
returned by the entire true subtree. Using only the last leaf's instruction
count could reuse a name from an earlier block. In a tree without locals,
only parameters and the entry zero cross blocks. The builder is consumed
before each reset and the staged function is published only after success.

Run `python3 -B docs/research/scalar-mlir/trees.py` with the tools above.
The [generator](trees.py) splits full-width input sets with pure expressions
and keeps a witness for every leaf. A Python evaluator follows the chosen
arm, short-circuits logic and wraps each arithmetic result. A separate
reference uses positional arguments, path-based names and the bridge's
individual scalar operations. Comparing complete generic MLIR readback
checks all definitions, uses and ordered edges before CPU lowering.
Neither reference reads compiler output.

**Measured** with Debian MLIR 19.1.7 on x86-64 Linux. Both generations
matched on 18 generated trees at depths 2–7, each with two parameter
orders, plus one control function. All 531 leaf paths were exercised.
Per generation 819 signed results agreed across Python, native and CPU
JIT execution. Swapping nested successors, testing an ancestor value,
redirecting a return and substituting another parameter all verified
and changed results. Replacing a local zero with an equal ancestor zero
also verified and changed readback while preserving the result. Using a
sibling's temporary failed stock dominance verification.

These checks depend on the generator, reference code and host toolchain.
They cover the sampled functions and inputs only. An independent next
check could repeat the same corpus with another stock MLIR release.

## Scoped immutable locals

```nabla
fn spread(x: i64, y: i64) -> i64 {
    let d = x - y;
    let negative = d < 0;
    if (negative) {
        let magnitude = 0 - d;
        return magnitude;
    } else {
        let magnitude = d;
        return magnitude;
    }
}

fn square(x: i64) -> i64 {
    let next = x + 1;
    return next * next;
}
```

Save these functions to `locals.nbl` and run the following with the tools above.

```sh
set -o pipefail
./tools/emit-mlir locals.nbl | mlir-opt
python3 -B docs/research/scalar-mlir/lets.py
```

**Scope.** The shared [statement parser](../../../compiler/statements.nbl)
binds a pending name before parsing its initializer. A read there fails.
Each initializer is checked and emitted once in source order, including in
an untaken arm. Its result is available to later initializers, conditions
and returns in that scope and its descendants. The two declarations of
`magnitude` reuse a spelling in disjoint scopes. A local can hide a runtime
intrinsic such as `put`. Hiding a live source declaration, using a sibling's
local or leaving a local unread fails. A straight-line function block needs
at least one statement before its return. No statements may follow a terminator.

**Lifetime.** As in [statement capture](../mlir-control-flow/README.md#capture-and-preconditions),
the key is the resolved declaration's byte offset in the expanded unit.
The [printer](../../../compiler/mlir_print.nbl) maps each live declaration
to an original parameter span or an already emitted function-wide SSA
number. It consumes each builder result before reset. Aliases copy that
value without emitting operations. Only new instructions take the current
base offset. Adding that offset to an older definition would redirect the
use or refer to a value that does not yet exist.

The optional target uses the block parser's cleanup buffer for this stack.
It rejects cleanup and bypasses native unwinding on fallthrough, so no
native defer record is pushed or unwound. Each entry is smaller than its
live symbol. Leaving an arm restores the stack mark while retaining the
advanced counters. Both children inherit only dominating values. The
function drops its parameters and checks unread locals before publishing
the staged body. [Standard tests](../../../tests/ir/lets.py) check builder
reuse, scope errors and late failure through the wrapper and raw frontend.

**Measured** with Debian MLIR 19.1.7 on x86-64 Linux. The [generator](lets.py)
uses all six parameter orders, all twelve scalar operators, independent
equal-valued definitions, aliases and nested conditions. Across 73 functions
per generation, stock generic readback matched a separately constructed
module before optimization. All 1,442 signed results per generation matched
the Python evaluator, native execution and CPU JIT, including signed extrema.

Swapping two initializers, reversing later references or redirecting the
return verified but changed the full result. Reordering two independent
definitions or substituting an equal-valued definition preserved the result
and still changed readback. Stock verification rejected a use from the
sibling arm. These are finite comparisons on trusted inputs. They give
no general correctness proof, production trust or optimized-code guarantee.
An independent next check could vary the nesting depth of declarations
while keeping each leaf's formula fixed.

## Local updates and joins

Run the [two source functions](../../../tests/ir/joins.nbl) through the
same optional entry point and the [CPU and readback checks](joins.py).

```sh
set -o pipefail
./tools/emit-mlir tests/ir/joins.nbl | mlir-opt --mlir-print-op-generic
python3 -B docs/research/scalar-mlir/joins.py
```

The existing parser checks each initializer and assignment. A `var` or
parameter can be reassigned. A `let` or module constant cannot. A write
alone does not count as a read. Lowering resolves both sides by declaration
offset and finishes the right side before replacing the destination.
An earlier alias retains its old value. In `update(8, 3, 1)`, `a` becomes
5, then `b` becomes −2, and the result is 15. Using the old `a` in the
second subtraction would produce 18.

**Two lifetimes.** Lexical scope drops arm-local bindings at the closing
brace. It leaves outer writes visible to the outgoing edge. Before the
first arm, the printer saves the current values of parameters and live
`var` declarations on a separate stack. After that arm it restores them
in reverse order for the false path. The restore leaves read flags and
fresh SSA numbers alone. An omitted `else` behaves like an empty block.
Siblings and later scopes can reuse local spellings.

Every continuing arm emits `cf.br` with the outer assignable values in
declaration order, including unchanged values. The join binds fresh i64
arguments in the same order. Immutable inputs already dominate the join.
One returning arm leaves one predecessor. Two returning arms need no join.
This follows the [branch experiment](../mlir-control-flow/README.md)
without capturing an executable graph or depending on parser hooks.

**Bounds.** Generic declarations are rejected before body processing, so
the optional path can use the empty specialization queue for snapshots.
It must be empty again before leaving the function. The 1 MiB buffer fits
65,536 saved 16-byte operands across active first arms. Even 250 parameters
at depth 256 fit. New mutable locals also consume this space. Wide joins
can reach the existing 64 MiB staging bound. Either overflow fails with
E002. The wrapper publishes nothing on failure. Revisit these storage
choices before allowing specialization or cleanup. These join fixtures
use only pure scalar arithmetic.

**Measured** on x86-64 Linux with Debian MLIR 19.1.7. Both generations
matched the [independent reference](joins.mlir) in complete generic readback
before optimization, including aliases, nested joins and an early return.
Swapping the two equal-valued false-edge definitions of `update` or
repeating one of them changes the readback while preserving the result. Stale inputs on
either edge and a swapped unequal pair change full signed results.
For each generation, 1,024 signed i64 results matched closed-form Python
arithmetic, native execution and stock CPU execution. These checks cover
finite cases. A further check could compare values on
each executed edge after stock control-flow simplification.

## Pure while loops

From the repository root with the optional tools above, run

```sh
set -o pipefail
./tools/emit-mlir tests/ir/loops.nbl | mlir-opt --mlir-print-op-generic
timeout 300 python3 -B docs/research/scalar-mlir/loops.py
```

**Contract.** The shared parser accepts braced `while` in the optional
subset, including nested loops, conditional updates and early returns.
Conditions, initializers, assignments and returns use the same pure, total
i64 expressions. The parser checks even a zero-trip body. For example,
`while (0) { x = put(x); }` fails. A loop can run zero times even if
its body returns on every path, so it cannot discharge the enclosing
function's return check. There is no trip bound or termination check.

**Lowering.** As in the [nested loop experiment](../mlir-control-flow/README.md#can-readback-separate-the-visits-of-two-nested-loops),
the initial edge and every continuing back-edge pass values in parallel.
Here each lexically live parameter and `var` gets one header argument in
declaration order, even when unchanged. Immutable aliases keep their
dominating definitions. The header tests the current i64 expression
against zero. The body evaluates assignments in order. For example, in
[scan](../mlir-control-flow/scan.nbl), with inputs (1, 1), adding the
old accumulator to the total would return 1 instead of 2. A return
ends its path without a back-edge.

The parser drops body locals before sending the back-edge. It then
recovers the header arguments by numbering the same mutable prefix from
the saved header base. Those values dominate the false successor,
including on the first test. Later instructions and labels continue
from the counters after the entire body. A nested loop can carry an
outer iteration's locals without extending their scope.

**Storage.** This reuses the existing binding stack and adds no loop
snapshots. Cleanup and specialization remain excluded. The
[standard checks](../../../tests/ir/loops.py) enter a loop at depth 256
with all 65,536 conditional snapshot slots occupied. One additional
saved operand fails with E002. An invalid predicate still fails before
that allocation. Wide transfers can still reach the 64 MiB function
staging limit. The wrapper publishes no bytes after a late failure.

**Measured** on x86-64 Linux with Debian MLIR 19.1.7. Both generations
matched the [independent generic readback reference](loops.mlir) for
`walk`. The [harness](loops.py) compared 120 sequences of header values
and returns against Python by inserting observers into a copy, including
the final false test. Uninstrumented stock CPU execution, native execution
and Python agreed on 696 signed results per generation across `walk` and
six generated nested functions, including zero and one trip, wraparound,
early return and distinct counter strides.

Nine edited modules still verified but differed in generic readback.
At (2, 0, 1), replacing the initial sum with the original x, swapping
the two updated values on the back-edge or swapping them at exit
preserved the entire observed sequence. Allowing a zero counter added a
visit without changing the return. Stale counter and predicate edits
were verified only because they can diverge. Using a body definition
at exit failed dominance verification.

These are finite checks on trusted sources and one host toolchain.
Only `walk` has an independent full CFG comparison. No equivalence proof,
optimized correspondence, retained IR or production ABI follows.

## Which observations survive stock optimization?

Run from the repository root with the same optional MLIR 19 tools on PATH.

```sh
timeout 300 python3 -B docs/research/scalar-mlir/optimized.py
```

[The experiment](optimized.py) combines [the join cases](../../../tests/ir/joins.nbl),
`walk`, [the loop cases](../../../tests/ir/loops.nbl) and
[two distinguishing functions](sites.nbl) in one checked source unit.
`pair` has successive loops, a branch inside the first and a symmetric
return. `vanish` writes a value that the return ignores. The first
generation uses [first.sh](first.sh) and `tools/emit-mlir FRONTEND FILE`.
The second uses `tools/emit-mlir FILE` and `./nabla run`. Both emit the
same MLIR bytes, so the stock experiments run once on that common input.

**Measured on x86-64 Linux, Debian MLIR 19.1.7 and GCC 14.2.** Each row
starts from the emission. CSE alone uses `--cse`. The last two rows use
`--canonicalize=region-simplify=MODE --cse --canonicalize=region-simplify=MODE`
in one `mlir-opt` invocation, with MODE shown in the table.

| Pipeline | Mapped sites / 19 | Mapped slots / 64 | Matched visits / 2,480 | Plain CPU results / 625 |
| --- | ---: | ---: | ---: | ---: |
| Parse and verify | 19 | 64 | 2,480 | 625 |
| CSE | 19 | 64 | 2,480 | 625 |
| normal | 16 | 50 | 2,430 | 625 |
| aggressive | 13 | 34 | 2,066 | 625 |

A site can retain only some slots. Visits count observations at those
sites, including zero-width tests. Omitted visits have **no trace result**.
The counts describe what this map can recover, not every value that could
be reconstructed by an analysis.

### Three different checks

1. **Raw structure.** Before optimization, generic stock readback checks
   `update`, `nested` and `walk` against [joins.mlir](joins.mlir) and
   [loops.mlir](loops.mlir), including operand positions. The other five
   functions have no independent full structural reference.
2. **Mapped observations.** The Python recurrence specifies visits and
   values without reading MLIR. A header occurs before every condition,
   including a final false test. A join occurs after a continuing arm.
   An early return ends that path immediately. A positive site tag precedes
   the ordered state, then a zero tag and full result close each call.
   [The mapper](sites.py) probes copies **after** the selected passes.
   The CPU executes the actual branch operands and block arguments.
3. **Sampled behavior.** Independently of probes, both native generations
   and each plain MLIR pipeline match the signed i64 results from Python,
   including wraparound, zero and one trip, nested loops and early returns.
   The caller is added after optimization. Stock `--convert-to-llvm`,
   `--reconcile-unrealized-casts` and `mlir-cpu-runner` execute the batches.
   Internal mutable state is an extra diagnostic, not an observable
   requirement on every legal implementation of these pure functions.

### How the map works

`FULL` is the explicit fixture map from function and raw printer label to
source parameters and live mutable locals in declaration order. For example,
`accumulate.loop4` is the inner test of `n, x, total, i`. Its `join7` follows
the single continuing arm of the early-return test. Its `join6` follows the
conditional addition. `NORMAL` and `AGGRESSIVE` specify the expected projections
before execution. An empty tuple records a test. `None` declines a site.
To add a case, supply checked source, finite inputs, an independent recurrence
and these maps. A missing requested site fails the run.

For a second optimization run the harness attaches MLIR name locations to
raw block argument definitions, such as `loc("accumulate.loop4.total")`.
The two argument-free headers in `empty` use their conditional terminators.
The stock printer exposes surviving locations with `--mlir-print-debuginfo`
and `--mlir-print-local-scope`. Dropping locations must give identical
generic readback to the plain run at that stage. Only uniquely mapped slots
in the specified function and block are read, in source order. A duplicate
location is rejected. Untagged forwarding blocks generate no events.
These are harness annotations on emitted text. They supply neither compiler
source spans nor proof of origin.

**One explicit edge map.** In both canonicalization runs, `pair.join`
disappears into `pair.loop3`. Two incoming edges from the initial conditional
carry the four join values into the header. The third comes from the loop
body. In the probe copy, check that particular successor shape and tuple
layout, route just the first two edges through a reporting block, and forward
all arguments unchanged. Keep the header observer on every visit. Recording
the join on every header visit instead adds two spurious events for
`pair(1, 0, 2, 1)` while still returning 11.

**Limits.** Both modes eliminate the two constant tests of `empty` and the
dead join of `vanish`. Aggressive simplification also removes the argument
sites for `nested.join8`, `accumulate.join7` and `pair.join4` (the latter
becomes selects and arithmetic). Only `total` remains at `accumulate.join6`.
The harness leaves missing slots out, even when a dominating value might
supply one. Inserting a call to report `x` at the `vanish` join **before**
aggressive optimization retains the branch and both arms. At `(7, 0)` and
`(7, 1)` it prints 6 and 8 respectively. The plain optimized function simply
returns `n`. A request for that full join after optimization fails.
Late probes can still affect subsequent LLVM lowering and execution.

### Distinguishing controls and handoff

- Passing all four `pair` arguments unchanged through a new latch block
  changes raw structure. All 240 projected traces and returns agree in
  each pipeline. Both canonicalization runs remove the forwarder.
- For `pair(1, 0, 2, 1)`, the first selected arm produces `(4, 3)`.
  Passing stale `x` yields `(3, 3)` and changes the result to 10. Swapping
  the pair on that edge or on the first loop's backedge changes the normal
  trace while preserving 11. All three edits pass stock verification.
- At `update(8, 3, 0)` two distinct subtractions both yield 5. Swapping
  their uses changes raw readback, preserves the trace and return, and
  yields identical generic readback after CSE.

**Recommendation.** Keep an independent positional check at emission and
compare plain behavior across optimization. Use mapped observations to
localize discrepancies only where a correspondence is available. A future
check could independently validate an edge-to-value map for the selects
replacing `pair.join4`, including a wrong condition and reversed operands.
This bounded experiment assumes trusted terminating inputs, the fixture
maps, MLIR 19 printer syntax and the host tools. It establishes no general
equivalence, termination, stable metadata contract or production trust
boundary. No compiler, ABI or default suite change is required.

## Transition plan

* Keep the [scalar subset](../../../spec/scalar-ir.md), bounded builder,
  eager evaluation preconditions below, native differential tests and
  [diagnostic comparisons](../../../tests/ir/mlir.py). Keep the text bridge
  as a separate comparison while the direct path is experimental.
* The [frozen verifier](../checked-ir.md#frozen-scalar-experiment) covers
  three slots and two parameters by value. Its checks confer no authority
  on a mutable block. Before retaining blocks or rewriting them, establish
  ownership across reset and check every definition, use and return.
* Before public enablement, check the shared source lowering independently,
  exercise supported toolchains and limits, and decide symbol, entry and
  failure conventions.
* Keep other effects and structured memory separate from hosted handles.
  The [control-flow experiments](../mlir-control-flow/README.md) supply trace tests and
  counterexamples for future work. They rely on restricted paths, parser
  hooks, counter bounds or fresh private allocations. Their assumptions
  do not generalize to arbitrary calls, statements or storage.

# Can the emitted scalar block feed stock MLIR?

**Measured.** Yes for the [pure, total i64 subset](../../../spec/scalar-ir.md)
on one x86-64 Linux CPU toolchain. The [bridge](bridge.py) reads the text
from [the compiler printer](../../../compiler/ir_print.nbl). It knows no
fixture names or source expressions. The [harness](check.py) adds only a
caller and an external [decimal printer](report.c) to the translated functions.
This is a disposable experiment. The native compiler still emits C.

## Reproduce

From the repository root, use the usual bootstrap tools plus Python 3.10+
and Debian `mlir-19-tools` on PATH. Tested on base
`fa954710b432850779633592c7c0ab40cda7c1af` with Python 3.12.14, GCC 14.2.0
and Debian 1:19.1.7-3+b1 ([LLVM 19.1.7](https://github.com/llvm/llvm-project/releases/tag/llvmorg-19.1.7)).
The normal build and tests need no MLIR installation.

```sh
set -o pipefail
export PATH="/usr/lib/llvm-19/bin:$PATH"
dir=docs/research/scalar-mlir
mlir-opt --version
./nabla emit-ir examples/scalar.nbl | python3 "$dir/bridge.py" | mlir-opt
python3 -B "$dir/check.py"
```

The CLI builds its IR tool with the second current compiler. For the first,
[first.sh](first.sh) repeats the [pinned bootstrap](../../../nabla) through
`first.c`, including the digest check. It builds the IR tool and native
program with that compiler. The harness requires identical emitted text,
then tests each generation separately. It feeds the complete translated
module to `mlir-opt --convert-to-llvm --reconcile-unrealized-casts` with
verification enabled and passes that stdout to `mlir-cpu-runner`.
Native `decimal` and JIT `report` print each signed i64 on its own line.
Only successful runs with exactly the expected rows count.

## What must be preserved?

**Inferred.** The reader accepts the printer's single-block form with
distinct named parameters, consecutive temporaries, earlier operands and a
final return. It renames parameters separately from temporaries and helper
values. It checks signed constant bounds and resolves each reference in
the current function before publishing any text.

- The i64 `arith.addi`, `subi` and `muli` operations omit `nsw` and `nuw`.
  Their low 64 bits give the required residue. For example, the sum of
  INT64_MAX and 1 must be negative in the next comparison.
- `arith.cmpi` uses signed ordering and equality or inequality. Logical
  operations test against zero before combining i1 values. Bitwise AND
  on 2 and 1 would give 0 despite two true inputs. Zero-extension
  (`arith.extui`) makes a true result 1 even when used in arithmetic.
- Eager evaluation is valid only because every operand is pure and total.
  Evaluating both sides of `0 && put(65)` would print A. The source
  compiler rejected that case with E120 and empty stdout. Calls, branches,
  effects and general Nabla syntax stay outside this reader.

## Observations

**Measured.** Both generations matched Python and native execution on
1,216 JIT results each. The [existing corpus](../../../tests/ir/corpus.py)
contributes 17 functions × 64 pairs. Two additional functions use a wrapped
sum in a comparison and multiply a comparison by 256 before adding a logical
value. The eight inputs include both signed extrema, zero and ±2^32.
Python evaluates the source cases independently of either IR, reducing
integers modulo 2^64 before signed observations and at the result.

| Case | Observed signed i64 |
| --- | ---: |
| Folded INT64_MAX + 1 | -9223372036854775808 |
| 2^32 × 2^32 | 0 |
| (INT64_MAX + 1) < 0 | 1 |
| flags(2, 2^32) | 257 |

**Controls.** Replacing the emitted folded minimum with zero changed its JIT
result to 0. Reversing the emitted operands for 2^32 minus 0 changed
+4294967296 to −4294967296. Both changes
preserve the low byte. Six malformed edits failed before lowering, covering
an out-of-range constant, undefined and non-final returns, a numbering gap,
a self-reference and wrong arity. An unknown i64 opcode failed separately
as unsupported. An empty stream supplies no functions and is unsupported.

**Limits and next question.** These observations trust the harness, host
toolchain and JIT. The first-generation recipe can drift from the driver.
The two compiler paths share a frontend. The text carries no evidence of
source provenance or effects, and these examples establish no general
equivalence, target ABI or backend choice. Could a consumer of the
[checked frozen snapshot](../checked-ir.md) reproduce the same operand
edges without relying on printer syntax? First compare a noncommutative
expression and a deliberately swapped operand after resetting the builder.

## Can the checked snapshot supply the edges directly?

**Measured.** On the same MLIR 19.1.7 toolchain, run the optional check from
the repository root with the PATH above.

```sh
python3 -B docs/research/scalar-mlir/frozen.py
```

The two probes now share [the existing freeze step](../../../tests/ir/frozen/freeze.nbl).
It parses the fixed two-parameter fixture, type checks its expression, lowers
into the real builder and copies the live instructions and return by value.
The [verifier](../../../tests/ir/frozen/verify.nbl) checks these references.
The [Nabla adapter](adapter.nbl) takes only `CheckedSnapshot`. It walks
`inspect_snapshot`, maps parameters to `%pN`, temporaries to `%vN`, and
emits stock MLIR directly from each live step and the return reference.
The scalar printer and Python text bridge are outside this path.

The [control](frozen.nbl) lowers `(y - x) * x + y` once. It swaps the first
step's left and right references in a copy and submits that copy to the same
verifier. Both snapshots pass. Both produce valid MLIR. At x = 4294967296
and y = 1 the difference survives multiplication, addition and return.

| First MLIR operation after the zero helper | Before reset | After writing 66, 67, 68 | Low byte |
| --- | ---: | ---: | ---: |
| `arith.subi %p1, %p0` | 4294967297 | 4294967297 | 1 |
| `arith.subi %p0, %p1` | -4294967295 | -4294967295 | 1 |

The [harness](frozen.py) requires identical MLIR before and after reuse and
across generations. It batches functions by renaming only their symbols.
Each phase goes separately through the LLVM conversion and CPU runner above.
Only the native reference compiles the swapped source. Independent Python
integer formulas use signed residues at the result and before signed
observations. Both generations matched all 20 × 64 results per phase,
including every current scalar opcode, both parameter returns, a folded
minimum, and a wrapped sum compared with zero.

**Limits.** The original three-slot bound excludes two of the 17 corpus
bodies. Both failed with status 2 and empty output. The skipped call
`0 && put(65)` also failed with empty output. Both compilers rejected
[passing a raw snapshot](unchecked.nbl) with E020. The fixture accepts
only the fixed header and pure total scalar expressions. The `swap` suffix
is a probe command. There is no new source syntax or dependency for normal
builds. This relies on the existing verifier, compiler and host assumptions
plus the experimental adapter and JIT for these observations. The changed
results show sensitivity to operand order. Structural acceptance alone
cannot detect a wrong translation. No general equivalence, effect handling
or backend choice follows. A next independent control could change only a
valid return reference while leaving every instruction intact.

## Can a checked diamond supply MLIR successor operands?

**Measured.** Yes for the [fixed diamonds](../checked-ir.md#diamond-execution-experiment)
on x86-64 Linux with MLIR 19.1.7, GCC 14.2 and Python 3.12. Run from the root
with the same optional tools as above.

```sh
export PATH="/usr/lib/llvm-19/bin:$PATH"
python3 -B docs/research/scalar-mlir/diamond.py
```

The [probe](diamond_probe.nbl) constructs the shapes from
[paths.nbl](../../../tests/ir/diamond/paths.nbl) and
[effects.nbl](../../../tests/ir/diamond/effects.nbl) by hand and passes each
through the existing [verifier](../../../tests/ir/diamond/verify.nbl).
The [emitter](diamond.nbl) accepts only `CheckedDiamond`. Both compiler
generations rejected [raw input](diamond_unchecked.nbl) with E020.
There is no source-to-diamond lowering here.

Each of the four blocks defines one logical negation using comparison with
zero and zero extension. Entry compares the indicated condition with zero
for `cf.cond_br`. Nonzero selects left. Each arm's `cf.br` passes its own
outgoing reference to the join's i64 argument. The return can read that
argument or the join result. See the [stock control-flow operations](https://github.com/llvm/llvm-project/blob/llvmorg-19.1.7/mlir/include/mlir/Dialect/ControlFlow/IR/ControlFlowOps.td).

The [harness](diamond.py) requires identical emitted functions across
generations. Each run adds a caller, verifies and lowers with `mlir-opt`
and executes with `mlir-cpu-runner`. The JIT uses libc `putchar` for the
fixed successful unstaged writes and [report](report.c) for the signed i64
return and LF. Comparison preserves every byte including line endings.

| Function | Expected observation | Rows per generation |
| --- | --- | ---: |
| d0, local results | 1 iff exactly one input is zero | 7 |
| d1, forwarded parameters | y if nonzero, otherwise x | 7 |
| d2, traced | ELJ then y if y is nonzero, otherwise ERJ then x | 5 |

All 19 matched checked execution, native conditionals and independent
Python expectations, including both signed extrema on the pure path.
The traced rows use the existing [native program](../../../tests/ir/diamond/native_effects.nbl)
and checked effects program unchanged.

**Controls.** Both changes passed MLIR verification and ran on both generations.

- d3 uses the checked fixture's inverted condition `!y`. At (0, 0) and
  (−7, −7), ERJ0 became ELJ0 and ELJ-7 became ERJ-7. Only the bytes
  distinguish these paths. The checked executor gave the same two changes.
- After emission, changing only d2's left edge from `%y` to `%x` at
  (0, 4294967296) changed ELJ4294967296 to ELJ0. The trace and low byte
  stayed equal. The original checked graph cannot detect that edit.

**Limits.** These observations rely on the fixture verifier, shared frontend,
host tools, libc and JIT. They cover neither IO failure nor arbitrary
graphs and establish no general equivalence or backend choice. The probe
could drift from the fixture constructors. A next check could change just
the emitted return from the argument to the join result with both edges
held fixed.

## Can source supply the condition and both edges?

**Measured.** Yes for the existing [choose function](../../../tests/ir/diamond/native_effects.nbl)
and three source variations. Run from the root with the optional tools above.
Tested at base `71666c891940500ebfeddf5827628926bb58a987` on x86-64 Linux
with Debian LLVM 19.1.7, GCC 14.2.0 and Python 3.12.14.

```sh
export PATH="/usr/lib/llvm-19/bin:$PATH"
python3 -B docs/research/scalar-mlir/source.py
```

The [statement reader](../../../compiler/statements.nbl) emits C as it
parses. There is no saved conditional to inspect. Running `./nabla emit-ir`
on `choose` alone gave E120 and empty stdout because scalar IR requires an
expression body. The optional [probe](source_probe.nbl) recognizes just
this function's fixed statement sequence, including the exact E, L, R and
J writes and the joined return. It checks through end of input before
publishing MLIR.

For the initializer, condition and assignments the probe calls the real
[parser and type checker](../../../compiler/expressions.nbl) and
[scalar lowerer](../../../compiler/ir_lower.nbl). Only x and y are bound. The
initializer must be a parameter. The other expressions may also negate
one parameter. Grouping survives parsing and disappears during lowering.
Before reusing the builder, the probe resolves parameter spans by value
and maps temporary zero from a single `Not` to the block's local result.
An unassigned right arm forwards the initializer. The existing diamond
shape still defines one negation per block. Unused negations are harmless
here because they are pure and total.

| Source case | Condition tested against zero | Left passes | Right passes |
| --- | --- | --- | --- |
| Original | `%y` | `%y` | `%x` |
| Invert only the condition | `%entry` (!y) | `%y` | `%x` |
| Initialize with y, branch on x, assign !(y) on the left | `%x` | `%left` (!y) | `%y` |
| Add only a right assignment of !x | `%y` | `%y` | `%right` (!x) |

The [harness](source.py) gives the same function text to the probe and
the native compiler, appending a caller only for native execution. Both
generations emitted identical MLIR through the existing checked emitter.
All 4 × 64 observations per generation matched native execution, stock
MLIR JIT and independent Python formulas for the exact trace, signed i64
return and LF. The inputs include both signed extrema.

- At (0, 0), inverting the condition changed `ERJ0` to `ELJ0`. Only the
  selected write distinguished the two sources.
- At (4294967296, 0), adding the right assignment changed `ERJ4294967296`
  to `ERJ0`. The trace and low byte stayed equal.

**Limits.** Every graph above passes the same dominance checks. A wrong
but available operand can pass them too. Source correspondence relies on
the fixed recognizer, shared frontend and differential observations. The
trace flag assumes successful unstaged writes. Changing R to L would make
that flag misrepresent the source. The probe rejected that edit, a binary
condition and a skipped call before emission. This needs no new executable
graph or production backend. A next experiment could test a condition that
reads the initialized local, which this probe deliberately leaves unbound.
