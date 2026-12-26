# ∇ Nabla

Nabla is an experimental scientific computing language built around a question. Can we specify what a computation must achieve, choose an algorithm separately, and check that optimized kernels still meet the original contract?
Our [design principles](docs/principles.md) explain how mathematical definitions, local mutation and explicit control over hardware fit together.


The native compiler emits C. An experimental [scalar IR](spec/scalar-ir.md) and a small test interpreter cover pure integer expressions. Lowering through MLIR to LLVM and WGSL remains a design goal. Proof checking and a wgpu runtime are research goals.

## Run the bootstrap compiler

On Linux with Bash, GCC, G++, Python 3.6+, sha256sum and diff installed, run from the checkout root. No package downloads are needed.

```sh
./nabla test
./nabla run tests/compile-pass/square.nbl
./nabla check compiler/main.nbl
./nabla build tests/compile-pass/square.nbl -o square
./nabla bootstrap --verify
```

The example prints 42. The compiler is [written in Nabla](compiler/main.nbl) and rebuilds itself using a pinned Nabla snapshot, a small Python reader and the C runtime. Each command builds in a fresh temporary directory. Use `./nabla emit-c FILE` to inspect the generated translation unit. Compile it with the runtime and flags in the driver.

This early subset supports i64 functions, expressions, local variables, branches, loops, modules, nominal records, type aliases, payload enums, exhaustive match expressions, [typed errors and deferred cleanup](spec/README.md#typed-failures-and-cleanup), byte IO, [checked byte buffers](spec/storage.md), [arena borrow checks](spec/arena.md) and [compile-time layout queries](spec/comptime.md). The frontend reports source locations for syntax and name errors. Some diagnostics still come from GCC. Use trusted source files.

Read the [working specification](spec/README.md), [bootstrap chain](docs/bootstrap/strategy.md) and [agent workflow](docs/workflow.md).

The default build works offline without Git, Rust or the legacy compiler.
To freeze the current compiler and rebuild it separately, choose a new directory.

```sh
./nabla bootstrap --export kit
(cd kit && sh rebuild.sh --verify)
./nabla --seed kit/nablac test
```

The [standalone kit](bootstrap/kit.md) includes expanded Nabla sources and a
generated C seed. Rebuilding it needs GCC and standard shell utilities.
The checkout still uses Python for imports. Only use trusted seed executables.
With Rust and full Git history, `./nabla --previous test` also rebuilds
through a [pinned previous compiler](docs/bootstrap/strategy.md#rebuild-through-a-pinned-compiler).

## Inspect scalar IR

Run `./nabla emit-ir examples/scalar.nbl` to see how two pure integer
functions lower into typed instruction blocks. The first computes `x * scale + Bias`. The compiler folds
`Bias` to 6 and emits a multiply, a constant and an add. See the
[format and current limits](spec/scalar-ir.md).

## Use the standard library

Dotted imports beginning with `std.` always use the bundled library, even
from outside this checkout. Use a distinct prefix such as `local.std.` for
project-specific libraries. The compiler itself imports [std.names](spec/names.md) to give
repeated identifier spellings a shared ID while keeping their source spans.

Run `./nabla run examples/lookup.nbl` to print `42`. The [example](examples/lookup.nbl)
maps a sensor ID to an index and reads its value from an arena-backed array.
The [compile-time layout query](spec/comptime.md) sizes the array in bytes.

| Import | Use |
| --- | --- |
| [std.arena](spec/arena.md) | Allocate bytes and invalidate views together on reset |
| [std.region](spec/regions.md) | Tie byte slices and read-only references to a lexical scope |
| [std.bytes](std/bytes.nbl) | Classify bytes and scan identifiers |
| [std.words](spec/words.md) | Keep fixed-length i64 slices in one arena |
| [std.reduce](spec/reduce.md) | Sum and find signed extrema over i64 slices |
| [std.vector](spec/vector.md) | Grow and truncate an i64 sequence |
| [std.map](spec/map.md) | Insert, replace and look up i64 values by i64 key |
| [std.text](spec/text.md) | Search and slice byte text without copying it |
| [std.interner](spec/interner.md) | Copy distinct byte strings and assign stable IDs |
| [std.names](spec/names.md) | Intern identifier spans in immutable source input |
| [std.bsearch](spec/bsearch.md) | Find lower bounds in sorted i64 slices |

## Try imports and pattern matching

```sh
./nabla check tests/types/imports/shapes.nbl
./nabla run tests/types/imports/main.nbl
./nabla run tests/types/nested.nbl
```

The first two commands check a library and run a client that imports its Span record. The last prints `AD` using a match expression that returns a nested record. See the [language examples](spec/README.md#modules-and-nominal-types).

## Try scoped storage

Run `./nabla run tests/arena/region.nbl` to exercise two regions sharing one arena, read-only byte references and cleanup on early exits. The expected output is `AAL.L.L..`. See [lexical regions](spec/regions.md) for a smaller example.

## Try generics

```sh
./nabla run tests/native/client.nbl
./nabla run tests/native/forward.nbl
./nabla run tests/native/callbacks.nbl
```

These print `ABCD`, `9H9` and `ABC`. They exercise imported templates, explicit operator selection and nested immutable captures. Read the [supported subset](spec/specialization.md).

## Try typed failures

```sh
./nabla run tests/errors/pipeline.nbl
./nabla check tests/types/fail/identity.nbl
```

The pipeline prints `ARra?|ARrBPpba!|ARrBPpCScba*`. Each lowercase letter marks a release. Compare read failure, parse failure and success. The second command intentionally fails with E020 and highlights both the wrong argument and the declared parameter type.

## Editor support

Run `./nabla lsp` for compiler diagnostics, checked semicolon fixes, go-to-definition and expression selection over stdio. The server and protocol tests use Python 3.6+ with the standard library. See [editor setup and limitations](tools/lsp/README.md). GitHub uses Rust highlighting for `.nbl` files.

## Language design

Start with the [pre-research vision](docs/vision.md), then read the [error handling walkthrough](docs/language/errors.md) and [research questions](docs/research/open-questions.md). The first compiler milestone is a self-hosting bootstrap. The following standalone experiment can serve as an independent reference.

## Dot product pilot

The [dot product specification](SPEC.md) separates two obligations. Equal vector lengths make the operation well-typed. Returning the exact sum of products makes the implementation correct. A program that always returns zero could pass the first check and fail the second.

Run `bash tests/check.sh` for the independent C++17 reference implementation.
