# Native specialization

The CLI and language server accept explicit generic function calls directly. The [Python experiment](generics.md) remains a separate comparison.

```nabla
fn add(x: i64, y: i64) -> i64 := x + y;
fn mul(x: i64, y: i64) -> i64 := x * y;
impl Binary<i64> using add;
impl Binary<i64> using mul;

fn fold<T: Binary>(x: T, y: T) -> T := combine(x, y);
fn map<T>(x: T, f: (T) -> T) -> T := f(x);

fn main() -> i64 {
    let bias = fold<i64 using add>(2, 3);
    return map<i64>(fold<i64 using mul>(2, 3), |n| n + bias) - 11;
}
```

## Functions

Declare one type parameter. Use it in parameter types, the return type, the success side of a typed result or as an explicit argument to another generic call. Each use supplies one type in angle brackets. The type must be visible at the call. A library can therefore accept a nominal type declared in its client. Type parameters stand for types and do not introduce constructors.

The compiler checks the signature at declaration and replays the body for each distinct function, nominal type and implementation. A recursive call with the same key reuses its prototype. Changing the implementation changes the key because addition and multiplication disagree at (2, 3). The queue holds up to 4096 instances. Each replay restores the declarations visible at the definition. Bodies with no instantiations receive delimiter scanning only. A successful library check leaves such bodies unverified. Include a client exercising each intended type.

## Binary evidence

Binary is a fixed capability with one operation `combine(T, T) -> T`. A registration names an earlier ordinary function with exactly this signature. An unqualified call requires exactly one registration for its concrete type at the call site. In the example, removing `using add` yields E081. An explicit selection must be registered. A constrained body passes its current implementation through a nested constrained call with the same formal type, unless that call explicitly selects another implementation. Use `combine` only for the operation in that scope. Registration asserts no mathematical laws.

## Immediate callbacks

The supported callback declaration has exactly the forwarding form shown above, with names chosen by the author. The second argument is an inline expression closure. The input, binder, closure result and function result share one concrete type. Capture any number of visible immutable bindings. Copy a mutable local or assignable parameter into a let first. Escaping closures and stored callbacks are unsupported.

Lowering binds the first argument exactly once, then evaluates the callback in that scope. A callback may use its input twice or ignore it without repeating or skipping effects. Keep the whole application in its original conditional context. Hoisting a call out of a skipped logical operand would run its effects. See [the trace](../tests/generics/map.nbl) and [nested captures](../tests/native/callbacks.nbl).

## Implementation

The compiler emits prototypes before their first caller with [temporary output staging](storage.md). Type checking, source locations and lowering operate on the original module stream. A body error can carry a related span at its first instantiation. A parameter mismatch prefers the declared parameter type. The Rust seed still accepts the old implementation syntax. Generic data declarations, inference, user-defined interfaces and arbitrary higher-order functions remain open.
