# Bootstrap chain

1. The Python loader expands imports starting at `compiler/main.nbl`. Rust translates the trusted [compiler source](../../compiler/main.nbl) to first.c. The seed rewrites tokens and typed signatures. It does not parse arbitrary user programs.
2. GCC builds the first compiler with [runtime.h](../../bootstrap/runtime.h). This is a Nabla program implementing its own scanner, expression and statement parsing, and C emission.
3. The first compiler translates its own source to second.c. GCC builds the second compiler, used by the CLI.
4. The second compiler translates the same source to third.c. Compare second.c and third.c byte for byte. Both executables run the conformance corpus.

The runtime supplies byte input, bounded storage, output, diagnostics and program entry. The chain still depends on Rust, GCC and that runtime. Binary reproducibility, logical correctness and independence from the host C implementation are separate milestones.

## Reproduction

On Linux x86-64 with Rust 1.85.1 and GCC 14.2.0, run `./nabla test` then `./nabla emit-c compiler/main.nbl | sha256sum`. The generated C digest for the typed error revision is `55e66c602a5fa18491b0f070a980eb2eae52c2b873944da1e44f44ec2a5f5c89`. Record the Git revision and versions when comparing results. A source change can legitimately change this digest. The fixed point compares generations of the same source.

See the [task graph](../../spec/tasks.md) for extension rules and remaining milestones.

## Compiler modules

Follow the imports from main through statements, exits, lower, cleanup, expressions, results, types, symbols and scanner. The scanner handles byte input. Symbols stores source spans and signature offsets. Types emits distinct C structs for records and tagged enums. Results interns a tagged union per error and success type pair. Cleanup stores deferred call sites on a lexical stack. Exits captures arguments and emits cleanup before returning. Expressions checks nominal IDs while parsing. Lower emits positional initializers and a switch for exhaustive matches. Statements checks local bindings, assignments and returns. Main parses function signatures and coordinates top-level declarations.

The seed translator still reads a single expanded stream and only supports the older implementation subset. Keep compiler code within that subset until a previous-stage release can bootstrap newer constructs. Applications can use records and match today.
