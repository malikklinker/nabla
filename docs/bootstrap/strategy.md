# Bootstrap chain

1. Check the SHA-256 of [the frozen compiler](../../bootstrap/previous.nbl). Rust translates only this file to C. GCC builds it with the current runtime.
2. Python expands imports from [compiler/main.nbl](../../compiler/main.nbl). The frozen executable translates this stream to first.c. GCC builds the first current compiler.
3. The first compiler translates its own source to second.c. GCC builds the second compiler, used by the CLI.
4. The second compiler translates the same source to third.c. Compare second.c and third.c byte for byte. Both executables run the conformance corpus.

The runtime supplies byte input, bounded storage, output, diagnostics and program entry. The chain still depends on Rust, GCC and that runtime. Binary reproducibility, logical correctness and independence from the host C implementation are separate milestones.

## Reproduction

On Linux x86-64 with Rust 1.85.1 and GCC 14.2.0, run `./nabla test` then `./nabla emit-c compiler/main.nbl | sha256sum`. The generated C digest for the native specialization revision is `73525197198a271672a6030e1dbba69bba1dae312cabb3da633434d29f3feae6`. Record the Git revision and versions when comparing results. A source change can legitimately change this digest. The fixed point compares generations of the same source.

See the [task graph](../../spec/tasks.md) for extension rules and remaining milestones.

## Compiler modules

Follow the imports from main through callbacks, templates, statements, exits, lower, cleanup, expressions, instances, evidence, results, types, symbols and scanner. The scanner handles byte input. Symbols stores source spans and signature offsets. Types emits distinct C structs for records and tagged enums. Results interns a tagged union per error and success type pair. Cleanup stores deferred call sites on a lexical stack. Exits captures arguments and emits cleanup before returning. Expressions checks nominal IDs while parsing. Lower emits positional initializers and a switch for exhaustive matches. Statements checks local bindings, assignments and returns. Main parses function signatures and coordinates top-level declarations.

[CompilerState and CompilerTables](../../compiler/symbols.nbl) group the live handles. The SymbolHeader layout also describes the start of a template frame. Frames share the instance queue so specializations discovered in a template reach the outer loop. The parser writes links into the [ExprNode](../../compiler/nodes.nbl) arena by offset. Constant evaluation and lowering read a completed node by value. Reading a snapshot before patching its children would lose those links.

## Compiler storage

The compiler uses seven buffers during parsing and an eighth for the
specialization frame. The first seven hold bindings, expressions, types,
signatures and Binary evidence, deferred calls, the instance queue and
[identifier spellings](../../spec/names.md). The runtime limit remains
eight buffers of 1 MiB each. The larger 48-byte SymbolEntry reduces the
maximum number of simultaneously live bindings compared with the old
40-byte entry.

Signatures and Binary registrations are append-only. The first word of
the signature buffer points to a list of registrations in declaration
order. Entries remain at stable byte offsets when other signatures are
appended. A delayed specialization must stop at registrations after its
call site. Reversing the list could hide an earlier valid implementation.
A dense set of registrations and signatures now competes for one buffer.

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

Run `./nabla test` and `./nabla --previous test` to exercise both paths.
The default build works from a source archive without Git. The optional
Git route builds the older compiler with its original runtime and driver.
Run `bash tests/bootstrap/compare.sh` to regenerate the snapshot from the
pin and compare generated compiler C across both builds. The snapshot
is the expanded source with trailing whitespace removed, including the
form feeds between these complete modules. Keep those boundaries in
the loader for arbitrary user modules.

When advancing the pin, choose a revision reproducible through the Rust
translator or preserve the intermediate stages. Update both revision
references, regenerate the snapshot and update the source and C digests.
A source digest detects accidental edits. Reviewing changes to the trusted
compiler and driver remains necessary.

## Compiler table layouts

[Signature and Parameter](../../compiler/signatures.nbl) describe a fixed
header followed by a variable number of parameter pairs. A template keeps
a separate copy of its bindings after its parameters. The signature stores
the offset of that copy. Instantiation restores the bindings, substitutes
concrete types and appends an optional operator alias. Counting the alias
as a parameter would change the restored scope.

The type table stores a TypeHeader, its TypeMember records and a cached
size word. Synthetic results use the same representation with two members.
The specialization queue, expression header and deferred call stack use
their own record strides. Offsets remain byte offsets into checked buffers.
The record layouts preserve the existing field order and zero sentinels.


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
  The [same-arena](../../tests/arena/borrow-fail/allocated-both.nbl) and
  [distinct-arena](../../tests/arena/borrow-distinct.nbl) fixtures compare
  two continuing arms that allocate different views. After resetting one
  arena, only the first case has a definitely stale view.
