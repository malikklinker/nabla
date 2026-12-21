# Bootstrap chain

1. The Python loader expands imports starting at `compiler/main.nbl`. Rust translates the trusted [compiler source](../../compiler/main.nbl) to first.c. The seed rewrites tokens and typed signatures. It does not parse arbitrary user programs.
2. GCC builds the first compiler with [runtime.h](../../bootstrap/runtime.h). This is a Nabla program implementing its own scanner, expression and statement parsing, and C emission.
3. The first compiler translates its own source to second.c. GCC builds the second compiler, used by the CLI.
4. The second compiler translates the same source to third.c. Compare second.c and third.c byte for byte. Both executables run the conformance corpus.

The runtime supplies byte input, bounded storage, output, diagnostics and program entry. The chain still depends on Rust, GCC and that runtime. Binary reproducibility, logical correctness and independence from the host C implementation are separate milestones.

## Reproduction

On Linux x86-64 with Rust 1.85.1 and GCC 14.2.0, run `./nabla test` then `./nabla emit-c compiler/main.nbl | sha256sum`. The generated C digest for the native specialization revision is `73525197198a271672a6030e1dbba69bba1dae312cabb3da633434d29f3feae6`. Record the Git revision and versions when comparing results. A source change can legitimately change this digest. The fixed point compares generations of the same source.

See the [task graph](../../spec/tasks.md) for extension rules and remaining milestones.

## Compiler modules

Follow the imports from main through callbacks, templates, statements, exits, lower, cleanup, expressions, instances, evidence, results, types, symbols and scanner. The scanner handles byte input. Symbols stores source spans and signature offsets. Types emits distinct C structs for records and tagged enums. Results interns a tagged union per error and success type pair. Cleanup stores deferred call sites on a lexical stack. Exits captures arguments and emits cleanup before returning. Expressions checks nominal IDs while parsing. Lower emits positional initializers and a switch for exhaustive matches. Statements checks local bindings, assignments and returns. Main parses function signatures and coordinates top-level declarations.

The seed translator still reads a single expanded stream and only supports the older implementation subset. Keep compiler code within that subset until a previous-stage release can bootstrap newer constructs. Applications can use records and match today.

## Rebuild through a pinned compiler

Run `./nabla --previous bootstrap --verify` in a full Git checkout. The
driver extracts only the compiler, tools, bootstrap sources and driver from
commit `3a57e06e4de44c6a064645fbe8495dfc5d7f517e` into a temporary directory.
It builds that compiler using its own loader, Rust seed and C runtime, then
checks the SHA-256 of the C it emits for its own source against the value
pinned in the current driver. This route also needs Git, tar and sha256sum.
It never fetches code or changes the checkout. A missing commit or digest
mismatch stops the build. The digest checks reproducibility on the documented
host. The pinned source and local build tools must still be trusted.

The pinned executable translates today's expanded compiler source. GCC
compiles that output with today's runtime. Both subsequent generations
are built from the current source. New compiler code must use syntax and
intrinsics understood by the pinned compiler. For example, a record is
available, but the two-argument size_of query must wait for a newer pin.

Run `./nabla --previous test` to exercise both current generations via
this route. While the current source still fits the Rust translator, also
run `./nabla test` and `bash tests/bootstrap/compare.sh`. The comparison
requires identical generated C across the two routes. Before adopting
syntax beyond the translator, make the pinned route the default and
move the direct-seed comparison to the last compatible revision.
