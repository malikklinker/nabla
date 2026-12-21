# Compile-time integer expressions and hosted layout

```nabla
type Point { x: i64, y: i64 }
type Sample { position: Point, weight: i64 }

fn main() -> i64 {
    decimal(size_of(Sample, 128));
    put(10);
    return offset_of(Sample, weight) - 16;
}
```

The program prints 3072, the byte count for 128 samples, and exits successfully. No array is allocated.

## Evaluation

Use `comptime(expression)` to require an integer constant. The ordinary expression parser resolves names, checks types and builds the tree. The evaluator accepts i64 literals, parentheses, nested constants, layout queries, arithmetic, comparisons and logical operators. Arithmetic wraps at 64 bits just as runtime i64 operations do. Depth is limited to 256 below the root. The compiler replaces the tree with a signed constant before C generation.

Only the listed expressions are eligible. Variables, function calls, matches and input operations are outside this subset. Check both operands for eligibility even where runtime evaluation could short-circuit. In particular `comptime(0 && at(0))` reports E100 without reading program input. Performing the read to obtain a constant would give the compiler authority over runtime input. This stage has no user function interpreter, effect inference or proof checker.

## Layout

The queries also work outside comptime. Supply a concrete type visible at the query. All current hosted values have eight-byte alignment. An i64 occupies eight bytes. A record stores its fields in declaration order. A tagged enum contains an eight-byte tag followed by space for its largest payload, if any. A result uses the same representation. These rules describe the current GNU C host and make no promise for GPU storage layouts.

- `size_of(Point)` yields 16.
- `size_of(Point, 2 + 1)` yields 48. The optional element count is evaluated under the same rules as `comptime`, even outside an explicit `comptime`. Zero gives zero bytes. Negative counts and byte sizes exceeding signed i64 report E102. Arithmetic *inside* the count still wraps. Only the final multiplication by the element stride is checked. For example, `size_of(i64, 2305843009213693952)` reports E102 while `comptime(size_of(i64) * 2305843009213693952)` wraps to zero.
- `align_of(Point)` yields 8.
- `offset_of(Point, y)` yields 8. E101 rejects a non-record owner.

Cache each layout once at declaration. Field types refer to earlier entries, which bounds work even for repeated subtrees. E102 rejects a total size beyond signed i64. This does not guarantee a host can allocate every representable object. Use checked allocation arithmetic for runtime capacities.

## Verification

The [layout test](../tests/comptime/layout.nbl) compares against [C sizeof, alignment and offsetof](../tests/comptime/mirror.c). The [test harness](../tests/comptime/check.sh) also verifies generated C before host optimization and reruns the integer oracle through comptime. Generated compiler C for the standalone revision has SHA-256 `abd249ec84e9341c2aaf488e30a030d2ad79864498ada1181ae547d24562efc2` on the documented bootstrap host.
