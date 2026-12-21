# Explicit function specialization experiment (part of B8)

Run from the repository root with Python 3.6 or later and the bootstrap toolchain.

```sh
temporary=$(mktemp -d)
python3 tools/specialize.py tests/generics/pass.nbl > "$temporary/example.nbl"
./nabla run "$temporary/example.nbl"
```

The expected output is `identity<T>(x)ABCD` with status zero. The tool runs
separately. The compiler, seed and language server still consume ordinary
bootstrap source. The harness can source `tests/generics/check.sh` after
building both compiler generations.

```nabla
type Box { value: i64 }
fn identity<T>(x: T) -> T := x;
fn main() -> i64 := identity<Box>(Box(42)).value - 42;
```

Use one flat file of otherwise valid bootstrap code. Reserve the generic
function name throughout the file. Declare all concrete types before the
template. Pass one explicit type argument, either i64 or a nominal record or
enum. Both block and expression bodies work. Keep the type parameter in
signature type positions only. Calls to generic functions inside templates,
unused templates, modules, generic data types and type inference are outside
the experiment. The sections below describe the only supported forms of
closure and interface resolution.

For `identity(1)` this prototype recommends a diagnostic. Writing
`identity<i64>(1)` makes the selection explicit while inference remains open.
For ordinary templates the tool emits one fresh function per distinct
function and type pair at the declaration site, in order of first use. It substitutes
signature slots and changes the callee, preserving argument expressions,
evaluation order and the original body's lexical context. Inlining by
substituting `mark(65)` for both occurrences of x in `x + x` would wrongly
print A twice. Merging two equally shaped records would wrongly permit
the call in `tests/generics/mismatch.nbl`.

## Single-value map with a nonescaping callback

```nabla
fn map<T>(x: T, f: (T) -> T) -> T := f(x);
fn main() -> i64 {
    let bias = 3;
    return map<i64>(4, |n| n + bias) - 7;
}
```

This special case accepts precisely the signature and immediate callback
application above, modulo names and trivia. It maps a single value. The
second argument must be an inline expression closure. Its expression can
use its parameter, numbers, parentheses, arithmetic and exactly one
captured local of type T. For `var bias = 3;` the pass rejects the capture.
Use `let` so that copying the value preserves the observation of a shared
immutable local. The downstream compiler checks the concrete argument and
capture types and ordinary initializer rules. Nested map calls in the first
argument, match blocks there, and calls within the closure are unsupported.

The pass creates one fresh helper per call site, in source order at the
template definition. It rewrites the example to the equivalent of
`helper(4, bias)` with `fn helper(n: i64, b: i64) -> i64 := n + b;`.
The original expression stays in argument position, even when the closure
uses its parameter twice. This preserves conditional execution and argument
evaluation order. Returning or storing a closure, or using the callback
for anything except the prescribed application, fails during expansion.
This syntactic restriction avoids any runtime closure representation and
does not establish general borrow safety.

## Experimental Binary evidence

```nabla
fn add(x: i64, y: i64) -> i64 := x + y;
fn mul(x: i64, y: i64) -> i64 := x * y;
impl Binary<i64> using add;
impl Binary<i64> using mul;
fn reduce<T: Binary>(x: T, y: T) -> T := combine(x, y);
fn main() -> i64 := reduce<i64 using mul>(2, 3) - 6;
```

This pass recognizes one built-in interface `Binary<T>` with one method
`combine(T,T) -> T`. Reserve `impl`, `Binary` and `using` for this syntax.
Register an ordinary, previously declared function with that exact signature
at file scope. The type must precede the function. Registrations are visible
from their declaration to the end of the file, keyed by nominal type name.
Duplicate registrations fail. See `tests/generics/evidence.nbl` for a record
implementation.

Explicit selection requires membership in the visible candidates. With no
selection, use the unique visible implementation. Missing evidence and
ambiguity both fail. For example, `reduce<i64>(2, 3)` above could yield 5 or
6, so choosing the first declaration silently would change program behavior.
Evidence inference never infers the type argument.

Only the exact forwarding template above is supported, modulo parameter,
type variable and function names. The pass redirects the call to the
selected ordinary function with the same operands in the same order. This
would be unsound for a template that swapped the arguments or did extra
work, so other bodies are rejected. There are no user-defined interfaces,
recursive searches, runtime dictionaries or checks of algebraic laws.

## Limits

This trusted-source Python pass recognizes tokens and template boundaries.
It assumes the ordinary grammar and reserves bootstrap names independently
of the compiler. It checks only instantiated bodies via the downstream
compiler, so an operation that works on i64 may fail on Box. Pass errors
use original byte offsets. Compiler diagnostics refer to expanded source.
Input and output each have a 1 MiB limit. A next test for compiler integration
would check that the nominal mismatch points back to the original call.
