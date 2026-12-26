# Bootstrap chain

1. Verify the [legacy snapshot](../../bootstrap/previous.nbl) against its source digest. Rust translates this file to C. GCC builds it with the current runtime.
2. Verify the [modern snapshot](../../bootstrap/modern.nbl) and build it through the legacy executable. It uses typed binary operators, exhaustive matches and typed failures. It understands module constants, aliases and opaque types.
3. Expand imports from [compiler/main.nbl](../../compiler/main.nbl) and use the modern executable to translate the current compiler to first.c. GCC builds the first current compiler.
4. The first compiler translates itself to second.c. GCC builds the second compiler used by the CLI.
5. The second compiler translates itself to third.c. Verification compares second.c and third.c byte for byte. Both current executables run the conformance corpus.

The runtime supplies byte input, bounded storage, output, diagnostics and program entry. The chain still depends on Rust, GCC and that runtime. Binary reproducibility, logical correctness and independence from the host C implementation are separate milestones.

## Reproduction

On Linux x86-64 with Rust 1.85.1 and GCC 14.2.0, run `./nabla test` then `./nabla emit-c compiler/main.nbl | sha256sum`. The generated C digest for the native specialization revision is `73525197198a271672a6030e1dbba69bba1dae312cabb3da633434d29f3feae6`. Record the Git revision and versions when comparing results. A source change can legitimately change this digest. The fixed point compares generations of the same source.

See the [task graph](../../spec/tasks.md) for extension rules and remaining milestones.

## Compiler modules

Follow the imports from main through callbacks, templates, statements, exits, lower, cleanup, expressions, instances, evidence, results, types, symbols and scanner. The scanner handles byte input. Symbols stores source spans and signature offsets. Types emits distinct C structs for records and tagged enums. Results interns a tagged union per error and success type pair. Cleanup stores deferred call sites on a lexical stack. Exits captures arguments and emits cleanup before returning. Expressions checks nominal IDs while parsing. Lower emits positional initializers and a switch for exhaustive matches. Statements checks local bindings, assignments and returns. Program parses function signatures and coordinates top-level declarations. The native and scalar entry points select a backend. Both initialize the borrow log after the signature before resolving parameters.

[CompilerState and CompilerTables](../../compiler/symbols.nbl) group the live handles. The SymbolHeader layout also describes the start of a template frame. Frames share the instance queue so specializations discovered in a template reach the outer loop. The parser writes links into the [ExprNode](../../compiler/nodes.nbl) arena by offset. Constant evaluation and lowering read a completed node by value. Reading a snapshot before patching its children would lose those links.

## Compiler storage

The native compiler uses seven buffers during parsing and an eighth for the
specialization frame. The scalar frontend instead uses the eighth slot for its builder. The first seven hold bindings, expressions, types,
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

The default build works from a source archive without Git. Run
`./nabla --previous test` in a checkout containing the pinned history to
rebuild from the earlier revision's own driver, compiler, standard library,
loader and runtime. This path also verifies the C digest of that compiler
on its own expanded input. No network access is required.

| Snapshot | Source revision |
| --- | --- |
| bootstrap/previous.nbl | `3a57e06e4de44c6a064645fbe8495dfc5d7f517e` |
| bootstrap/modern.nbl | `b0eb1c003294d930dcc2b0927ef9086639c6bbcf` |

Run `bash tests/bootstrap/compare.sh` to reconstruct both snapshots and
compare generated C across both builds. The snapshots strip trailing
whitespace, including module separators, from these particular complete
modules. Check that removing boundaries is safe before advancing the pin.
Opaque declarations depend on those boundaries, so the live compiler
always receives expanded input with separators intact.

Preserve the pinned history when integrating this branch. A squash or
rebase that discards the modern revision breaks the optional Git route.
For a new pin, first verify a compatible release, update both revision
references, regenerate the source and digests, then rerun both suites.
The hashes detect accidental changes. Both paths trust their source and
host tools and share compiler ancestry.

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
the modern revision above. The driver archives that revision's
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
