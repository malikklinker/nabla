# Scalar IR

Run `./nabla emit-ir examples/scalar.nbl`. The first function in the
[example](../examples/scalar.nbl) lowers to

```text
fn @affine(%x: i64, %scale: i64) -> i64 {
  %0 = mul.i64 %x, %scale
  %1 = const.i64 6
  %2 = add.i64 %0, %1
  ret %2
}
```

This experimental text format describes pure integer expressions. It has
one block per function, with named arguments and numbered instruction
results. Each result is defined exactly once. Numbers start at zero in
each function. All operands precede their use. The final instruction
returns a value, which may be a parameter. Names cannot start with a digit.

## Accepted inputs

The shared module loader expands imports. All declarations in the expanded
unit must be module constants or concrete functions taking and returning
i64. Functions use `:=` bodies. The usual parser, name resolution, parameter
checks and constant evaluator apply. A library can omit main. Folded
constants become immediates. Grouping affects evaluation order without
creating an instruction.

| Instruction | Meaning |
| --- | --- |
| `const.i64` | Signed decimal immediate |
| `add.i64`, `sub.i64`, `mul.i64` | Two's-complement arithmetic wrapping modulo 2^64 |
| `eq.i64`, `ne.i64`, `lt.i64`, `le.i64`, `gt.i64`, `ge.i64` | Signed comparison producing 0 or 1 |
| `not.i64`, `and.i64`, `or.i64` | Boolean operations on nonzero truth values producing 0 or 1 |
| `ret` | Return a single i64 |

Lowering visits both operands left to right. Eager evaluation of logical
operands preserves the result because all supported operations are pure
and total. For example, `0 && put(65)` would print a byte if lowered eagerly.
The scalar backend rejects that call with E120. Native code still skips it.
Calls, block bodies, generic functions and nominal declarations are outside
this subset. The CLI publishes output only after successful translation.

## Implementation and tests

[Program dispatch](../compiler/program.nbl) chooses a backend while sharing
the signature reader. [ScalarOp](../compiler/scalar.nbl) is a temporary view
of a checked expression. Operand IDs expire when the parser resets its arena.
The constant folder reports typed failures carrying those IDs. The
[lowerer](../compiler/ir_lower.nbl) builds a complete [instruction block](../compiler/ir_block.nbl)
before the [printer](../compiler/ir_print.nbl) emits the function header.
A rejected expression therefore leaves no partial function in raw output.

An `IrBlock` holds an ordered list of instructions and a return value.
`IrValue` names an input by its resolved declaration span or a temporary by
instruction index. Reading an instruction rejects references to itself or later results.
The builder stores fixed-size records in a bounded buffer. Each expression
node produces at most one record, smaller than the node itself. The buffer
is reused for each function. Consume the block before the next `ir_reset`.
Source spans require the original input, but the block has no expression
tree references. Native executables still use the C backend.
An [optional compiler experiment](../docs/research/scalar-mlir/README.md)
prints stock MLIR directly from the same block. Run
`./tools/emit-mlir examples/scalar.nbl` to inspect it. Only that optional
command also accepts [return trees](../docs/research/scalar-mlir/README.md#pure-return-trees),
[local updates and joins](../docs/research/scalar-mlir/README.md#local-updates-and-joins),
[while loops](../docs/research/scalar-mlir/README.md#pure-while-loops),
[checked calls](../docs/research/scalar-mlir/README.md#checked-scalar-calls)
and [hosted byte and word storage](../docs/research/scalar-mlir/README.md#hosted-word-storage).
Blocks can contain initialized `let` and `var` bindings, assignments to
`var` or by-value parameters, braced `if` with optional braced `else`,
braced `while` and returns. Pure i64 expressions may call earlier checked
monomorphic functions, including imports. A callee must have no hosted
arena effect and use either `:=` or a block containing only `let`, braced
conditionals and returns. All paths through that block must return.
Direct `bytes_new`, `bytes_len`, `bytes_resize`, `bytes_get`, `bytes_set`,
`load64` and `store64` expressions and call statements share one instance
of the [hosted runtime](storage.md). Any such call, even in a skipped
operand, excludes the callee, as does a loop, `var` or assignment anywhere
in the body. Ordinary `emit-ir` rejects these calls with E120.
Calls on the right of `&&` or `||` execute only on the selected edge.
Each assignment reads the values before its update.
A loop tests the current values before each iteration and starts a fresh
body scope on each true test. Normal lexical scope and unread-local checks
apply. The checker requires a return even if a loop runs zero times.
The optional command does not check termination. A bare root
return and statements after a guaranteed exit remain unsupported.
The scalar text format remains single-block and `emit-ir` rejects blocks with E120.

[The differential test](../tests/ir/check.py) interprets emitted instructions
using Python integers reduced to signed 64 bits. It compares 17 functions
over 64 input pairs against compiled Nabla, including signed extrema. It also checks buffer reuse after a 4,095-instruction body and absence of partial output on a rejected call.
The [operator tests](../tests/numeric/operators.py) also compare native and
folded expressions with independently specified results. Both native and IR
paths share a frontend, so agreement cannot rule out a common parser bug.
