# Nabla 0.1 working specification

The [grammar](grammar.ebnf) describes the first self-hosting subset. Treat examples outside this directory and the conformance suite as proposals. The [task graph](tasks.md) separates planned features from executable ones.

## Current rules

- ASCII identifiers. Spaces, tabs, LF and CR separate tokens. Two slashes start a comment to LF. Identifiers are case sensitive. Avoid keywords as identifiers. Locals may hide a runtime intrinsic. Top-level names may not.
- Define functions before use. Direct recursion works. The seed permits up to 250 parameters per function. Every path must return a value or raise a typed failure. The checker treats a loop as potentially executing zero times. A program defines exactly one zero-argument main. Its low eight result bits become the process status.
- Blocks introduce local scopes. Bindings require initializers. Use let for immutable values and var for reassignment. The compiler rejects shadowing any live binding, redeclaring runtime names and reading a name in its own initializer. A nested name becomes available for reuse after its block ends. Parameters are passed by value.
- Decimal literals range from 0 through 9223372036854775807. Write subtraction for negative values. Binary arithmetic on i64 wraps in two's complement on the supported GCC host. Operators associate left within each binary level. Comparisons and logical operations yield 0 or 1. Only zero is false. Logical AND and OR short-circuit left to right.
- Evaluate binary operands and call arguments exactly once, left to right, except for a skipped right operand of && or ||. A while condition runs again before each iteration. Arithmetic and comparisons produce i64. For example, pair(mark(65), mark(66)) must print AB if mark writes and returns its argument. Direct C call emission previously allowed BA.
- Runtime input is buffered on first use, up to 1 MiB through EOF. at(k) reads a byte relative to the cursor or returns negative one outside the input. step() advances unless at EOF. starts("text") checks a prefix. emit("text") and put(byte) write stdout. These mutation and output calls return zero. fail("reason") reports E001 with the zero-based byte offset and exits 1. IO failure or oversized input exits 74. Text literals have no escapes.
- check compiles the generated C to an object. Running or building also links it. The CLI shows the first error with a code, file, one-based line and byte column, and an underline on the first affected line. Tabs occupy one source byte and expand to four-column stops for display. Related spans can point into imported files. The LSP uses UTF-16 positions. The raw compiler retains E001 snapshots unless NABLA_DIAGNOSTICS=1 requests structured output. Unread local bindings and missing returns are frontend errors. Some invalid programs can still trigger GCC diagnostics. The parser accepts some syntax outside the grammar and does not enforce every source restriction. Use trusted sources only.

## Modules and nominal types

```nabla
// shapes.nbl
module shapes;
type Span { start: i64, end: i64 }
enum Edge { Start, End }
fn get(s: Span, edge: Edge) -> i64 {
    return match edge { Edge.Start => s.start, Edge.End => s.end };
}
```

```nabla
// main.nbl
use shapes;
fn main() -> i64 := get(Span(3, 7), Edge.End) - 7;
```

The optional module label identifies a library for check and the LSP. Executables require a zero-parameter main returning i64. Imports precede declarations. The shared Python loader maps `use math.shapes;` to `math/shapes.nbl` relative to the importing file. Dotted names beginning with `std.` resolve under the bundled standard library next to the driver. For example, `use std.arena;` always loads the bundled library, even if the application has a local std/arena.nbl. Bare `use std;` remains relative. Imports require a local source path. The loader visits dependencies first in source order, includes each path once and rejects cycles, missing files, traversal and symlink components with E003. The combined input including separators must fit in 1 MiB. Labels are descriptive. File paths determine identity. Imported and transitive declarations share one scope without import aliases. Duplicate declarations fail. The frozen Nabla compiler consumes the expanded current compiler source. The default reader translates only the pinned modern snapshot. A [standalone release](../docs/bootstrap/strategy.md#standalone-release) uses pre-expanded sources. The historical comparison still uses Rust.

Records require one or more named fields with previously declared types. Constructors take arguments in field order. Use dot access for projections. Reassign a whole mutable value to replace it. Recursive layouts, field mutation and named constructor arguments are future work. Two declarations with identical layouts are distinct. Locals infer types from their initializers. Parameters and results have explicit types. Operators and conditions still require i64.

A declaration such as `type Range = Span;` gives an existing type another name. The target must already be visible. Alias chains preserve identity in annotations, constructors, patterns, layout queries and specialization. An alias of i64 has no constructor. For example `type Count = i64;` allows an i64 argument where Count is expected, while `type Count { value: i64 }` requires a record. Resolving aliases before checking types preserves this distinction only for explicit aliases. Collapsing records with equal fields would erase nominal identity.

An `opaque type` record exposes its nominal type, size and alignment. Its constructor, projections and field offsets are available only in its defining file. The compiler checks the source location of a generic body when specializing it. An alias retains the original access restriction.

Enums have one or more variants. Each may carry one previously declared type. Qualify each variant with its type name. A match is an expression. Evaluate its subject once, require exactly one arm per variant and evaluate only the selected arm. All arms must agree on their result type. Bind a payload with a single immutable name scoped to its arm. Wildcards and guards remain future work.

## Typed failures and cleanup

```nabla
enum Fault { Bad(i64), Empty }

fn read(n: i64) -> Fault!i64 {
    if (n == 0) { fail Fault.Empty; }
    return n;
}

fn process(n: i64) -> Fault!i64 {
    defer put(46);
    return try read(n) + 1;
}

fn main() -> i64 {
    return match process(0) {
        Ok(value) => value,
        Err(error) => match error { Fault.Bad(code) => code, Fault.Empty => 0 }
    };
}
```

The program prints a dot and exits successfully. A signature `E!T` requires an enum E. A return supplies T and a typed failure supplies E. Calls produce a tagged result. Handle it with exhaustive Ok and Err arms or use prefix `try` to obtain T. Propagation requires the same error enum in the enclosing signature. Success types may differ. A standalone `try read(n);` discards only the success value. The compiler rejects a bare fallible call statement and an unread result binding. This check tracks syntactic reads and does not prove handling on every path.

A defer registers a direct infallible call for the current block. Capture its arguments by value from left to right at registration. Register only after all arguments succeed. Evaluate the exit value before running cleanup. Each exited block runs its registered calls in reverse order, including on fallthrough, return, typed failure and propagation. Each loop iteration creates a fresh scope. For example, `var x = 65; defer put(x); x = 66;` captures A even if a later read observes B. The legacy `fail("message")` intrinsic terminates the process immediately and bypasses cleanup. Runtime aborts have the same limitation.

See [the failure injection example](../tests/errors/pipeline.nbl) and [nested cleanup captures](../tests/errors/capture.nbl).

See [native specialization](specialization.md) for generic functions, Binary selection and immediate callbacks.

See [compile-time expressions and layout](comptime.md) for constant evaluation, field offsets and checked array byte counts.

The [lexical region library](regions.md) adds scoped allocation, automatic close and checked read-only byte references.

The [hosted arena](arena.md) supports simultaneous allocations and diagnoses stale slice operations after a known successful reset.

## Compiler storage

See [the byte buffer ABI](storage.md) for the checked storage intrinsics. The compiler uses one buffer as a stack of active names. It records the old length at scope entry and shrinks the buffer on exit. A function registers its arity before checking its body, allowing direct recursion. Lookup scans live [SymbolEntry](../compiler/symbols.nbl) records in reverse order, comparing [interned spelling IDs](names.md). Entries retain their own source spans for diagnostics. The name pool is shared across scopes and template frames. A pool that fills up continues to recognize its earlier IDs. New spellings then use zero and compare by source bytes. The compiler and compiled programs run in separate processes.

## Expression lowering

The precedence parser allocates a tree per expression in a second bounded buffer. Nodes record half-open UTF-8 byte spans, children, decoded integer values and operator codes. The [scalar IR](scalar-ir.md) backend uses the same checked expression tree. Groups keep their own spans. The buffer is reused after lowering. The current limits are 16,383 nodes per expression and depth 256 below the root. Resource limits are bootstrap constraints.

Generated GNU C11 uses statement expressions to bind arguments in order and save each binary left operand before evaluating its right. Keep the right operand of a logical operator inside the condition. Hoisting it would change the behavior of `0 && fail("unreachable")`. Expression spans survive as `/*@start:end*/` comments and can be requested separately by the language server.

## Target 0.1 syntax, pending implementation

```nabla
module scan;
use std.alloc.Arena;

pub type Span { start: usize, end: usize }
enum ScanError { UnexpectedByte(usize), Exhausted }
trait Source<T: Type> { read: (&T, usize) -> u8 }
type Token<T: Type> { span: Span, value: T }

pub fn scan(input: &[u8], arena: &mut Arena) -> ScanError!Span {
    region scratch using arena {
        let start = try first_token(input);
        return Span { start: start, end: start + 1 };
    }
}
```

Nominal declarations create distinct identities. An alias preserves identity. Match must cover each enum case. Generics specialize at concrete arguments. Closures capture borrows unless explicitly moved. A returned borrow cannot outlive its source. Raw dereference requires unsafe. Infer usage and allow explicit 0/erased and 1/linear constraints. Distinguish a region's lifetime from allocator selection.

Try forwards typed failures and exits through cleanup. Keep error translation separate where possible. A retry that changes a numerical algorithm must stay visible. Restrict initial compile-time evaluation to pure bounded expressions and reject runtime-only dependencies. Resolve explicit interface arguments before unique inferred implementations. Ambiguity requires a diagnostic.

The default foundation will distinguish Prop and Type. The seed has no proof checker. Future foundations supply their own elaboration and logical checks. Safe executable lowering must retain sufficient evidence for shared resource verification. See the [ownership study](../docs/research/ownership.md).
