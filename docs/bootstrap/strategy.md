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

## Previous-stage rebuild

Run `./nabla bootstrap --previous` with Git, tar and local history containing
`3a57e06e4de44c6a064645fbe8495dfc5d7f517e`. The driver archives that revision's
compiler, loader, seed, runtime and build script into a temporary directory.
The archived driver builds its own compiler. That executable translates the
current expanded source, which links against the current runtime. This migrated
compiler must regenerate the same C as the current bootstrap fixed point.
Both the migrated compiler and its successor run the pass/fail conformance
corpus. No network access or checked-in generated files are needed. Normal
`./nabla test` remains usable from a source archive without Git history.

This comparison assumes a trusted pinned checkout, both loaders, the Rust
translator and the host C toolchain. It exercises an upgrade path on the same
host. The two builds share ancestry and can share bugs.

## Bootstrap handoff

- `std/bytes.nbl` centralizes ASCII scanning for the frontend. A seek
  replaces repeated steps only for an in-bounds destination. Overshooting
  EOF must saturate, since an unchecked seek would abort. The loader resolves
  dotted std imports against the bundled library.
- `compiler/borrows.nbl` tracks direct hosted arena operations. Review the
  [marker contract and unchecked paths](../../spec/arena.md#trust-boundary-and-verification)
  before changing `std/arena.nbl`. `compiler/regions.nbl` lowers lexical
  regions using the marked `std/region.nbl` hooks. Untracked escapes rely
  on runtime checks. General references and raw pointer safety remain open.
- `compiler/types.nbl` resolves aliases and restricts opaque records. `compiler/layout.nbl` checks array
  byte counts. `compiler/declarations.nbl` folds module constants.
  The Rust seed still accepts only the implementation subset.
- Run `bash tests/check.sh`, `./nabla test` and `./nabla bootstrap --previous`.
  Next, compare two continuing arms that allocate different views of the
  same arena with a pair that allocate from distinct arenas. After resetting
  one arena, only the first case has a definitely stale view.
