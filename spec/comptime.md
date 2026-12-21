# Compile-time integer expressions and hosted layout

```nabla
type Point { x: i64, y: i64 }
type Sample { position: Point, weight: i64 }
const Count = 16 * 8;

fn main() -> i64 {
    decimal(array_size(Sample, Count));
    put(10);
    return offset_of(Sample, weight) - 16;
}
```

The program prints 3072, the byte count for 128 samples, and exits successfully. No array is allocated.

## Evaluation

Use `comptime(expression)` to require an integer constant. The ordinary expression parser resolves names, checks types and builds the tree. The evaluator accepts i64 literals, parentheses, nested constants, layout queries, arithmetic, comparisons and logical operators. Arithmetic wraps at 64 bits just as runtime i64 operations do. Depth is limited to 256 below the root. The compiler replaces the tree with a signed constant before C generation.

Only the listed expressions are eligible. Variables, function calls, matches and input operations are outside this subset. Check both operands for eligibility even where runtime evaluation could short-circuit. In particular `comptime(0 && at(0))` reports E100 without reading program input. Performing the read to obtain a constant would give the compiler authority over runtime input. This stage has no user function interpreter, effect inference or proof checker.

## Named integer constants

At module scope, `const Name = expression;` checks and folds an i64 initializer using the same rules as `comptime`, even when unused. Each reference copies the stored i64 into the expression tree. A chain of declarations does not recursively expand earlier initializers. The ordinary symbol and expression buffer bounds apply.

Constants share the namespace of functions and types. A later declaration may use earlier constants, including imported ones. Forward references, self-references, shadowing and reassignment are errors. A generic body sees only constants in scope at its definition. Local `let` bindings are still runtime values.

Substituting the folded value preserves result and effects because eligible initializers are pure and immutable. Allowing `const N = at(0);` would make the compiler depend on runtime input. E100 rejects it even in a skipped operand such as `0 && at(0)`. The Rust seed only translates the frozen compiler, which does not use this declaration syntax.

## Layout

The queries also work outside comptime. Supply a concrete type visible at the query. All current hosted values have eight-byte alignment. An i64 occupies eight bytes. A record stores its fields in declaration order. A tagged enum contains an eight-byte tag followed by space for its largest payload, if any. A result uses the same representation. These rules describe the current GNU C host and make no promise for GPU storage layouts.

- `size_of(Point)` yields 16.
- `size_of(Point, 2 + 1)` yields 48.
- `align_of(Point)` yields 8.
- `offset_of(Point, y)` yields 8. E101 rejects a non-record owner.
- `array_size(Point, 2 + 3)` yields 80. The element stride is the hosted size of Point.

### Specialized layout queries

In a generic function body, each query can use the type parameter. For example, `fn bytes<T>() -> i64 := array_size(T, 3);` yields 24 for `bytes<i64>()` and 48 for `bytes<Point>()`. Fold the query only after substitution. Reusing the first result across both specializations would undercount the second array.

The caller can supply a type declared after the generic function. An explicit type name inside the body still has to be visible at the definition. Each instantiated body checks its own field names and byte counts. Uninstantiated bodies receive only the usual [delimiter scan](specialization.md). The Rust seed does not evaluate queries or specialize user programs.

### Checked array byte counts

`array_size(T, count)` takes a visible concrete type and a pure i64 constant expression. No explicit `comptime` is required. The count follows ordinary wrapping i64 expression rules. E100 rejects runtime dependencies even in skipped operands. A negative result reports E103. Zero elements occupy zero bytes. The two-argument spelling `size_of(T, count)` uses the same rules and retains E102 for negative counts for compatibility.

The compiler checks the final multiplication separately. It emits the exact byte count if it fits signed i64 and reports E102 otherwise. For example, `array_size(i64, 2305843009213693952)` is an error even though multiplying that length by eight with ordinary i64 arithmetic yields zero. Replacing ordinary multiplication with this query preserves the result only for nonnegative constant counts whose byte count fits. This query introduces no array values or storage.

Cache each layout once at declaration. Field types refer to earlier entries, which bounds work even for repeated subtrees. E102 rejects a total size beyond signed i64. This does not guarantee a host can allocate every representable object. Use checked allocation arithmetic for runtime capacities.

## Verification

[Array boundary cases](../tests/comptime/array_limits.py) use Python integers to compute the largest valid count and first invalid count for ten record widths.

The [layout test](../tests/comptime/layout.nbl) compares against [C sizeof, alignment and offsetof](../tests/comptime/mirror.c). The [test harness](../tests/comptime/check.sh) also verifies generated C before host optimization and reruns the integer oracle through comptime. Generated compiler C for the standalone revision has SHA-256 `abd249ec84e9341c2aaf488e30a030d2ad79864498ada1181ae547d24562efc2` on the documented bootstrap host.
