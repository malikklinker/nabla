# Bootstrap chain

1. Rust translates the trusted [compiler source](../../compiler/main.nbl) to first.c. The seed rewrites tokens and typed signatures. It does not parse arbitrary user programs.
2. GCC builds the first compiler with [runtime.h](../../bootstrap/runtime.h). This is a Nabla program implementing its own scanner, expression and statement parsing, and C emission.
3. The first compiler translates its own source to second.c. GCC builds the second compiler, used by the CLI.
4. The second compiler translates the same source to third.c. Compare second.c and third.c byte for byte. Both executables run the conformance corpus.

The runtime supplies byte input, bounded storage, output, diagnostics and program entry. The chain still depends on Rust, GCC and that runtime. Binary reproducibility, logical correctness and independence from the host C implementation are separate milestones.

## Reproduction

On Linux x86-64 with Rust 1.85.1 and GCC 14.2.0, run `./nabla test` then `./nabla emit-c compiler/main.nbl | sha256sum`. The generated C digest for the scoped symbol table revision is `6c21b3355e2e11cf274fa426a215e3d1a1fc2fed6571c27d7fe6f18d7449e4b9`. Record the Git revision and versions when comparing results. A source change can legitimately change this digest. The fixed point compares generations of the same source.

See the [task graph](../../spec/tasks.md) for extension rules and remaining milestones.
