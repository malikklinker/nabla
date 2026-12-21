# Self-hosting as the first compiler milestone

**Commitment.** Write the compiler in a genuine subset of Nabla as early as practical. Keep the external seed small enough to review. The [dot product pilot](../../SPEC.md) remains a separate numerical experiment.

**Candidate path**

1. Handwrite a small Nabla lexer and diagnostic formatter as design fixtures. Identify the minimal slices, tagged errors, iteration, memory and module facilities they need.
2. Try a Rust seed emitting portable C for that subset. Specify integer behavior, evaluation order, layout and failure paths so host behavior cannot silently choose Nabla semantics. Compare an interpreter seed before committing.
3. Compile the Nabla compiler with the seed. Use that binary to compile the same sources again. Rebuild once more with identical inputs and compare deterministic outputs of the last two generations.
4. Record hashes, toolchain versions, flags, target and sources. Run positive and negative fixtures across generations. Investigate mismatches before freezing a seed.

A stable output can preserve a stable bug. Keep independent conformance examples and a separately auditable logical checker. Decide how to introduce new syntax while the previous compiler still builds the next one. Keep full proof search, accelerator backends and advanced macros outside the minimal seed unless a fixture demonstrates the need.
