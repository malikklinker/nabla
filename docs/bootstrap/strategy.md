# Bootstrap chain

1. The [snapshot reader](../../bootstrap/seed.py) checks the SHA-256 of [modern.nbl](../../bootstrap/modern.nbl) before translating it into a disposable GNU C compiler. GCC builds that compiler with the current runtime.
2. That executable translates the same frozen Nabla file. Require the exact generated C digest from the historical build before compiling that C as the modern seed.
3. Expand imports from [compiler/main.nbl](../../compiler/main.nbl) and use the modern executable to translate the current compiler to first.c. GCC builds the first current compiler.
4. The first compiler translates itself to second.c. GCC builds the second compiler used by the CLI.
5. The second compiler translates itself to third.c. Verification compares second.c and third.c byte for byte. Both current executables run the conformance corpus.

The default build compiles the reader and the digest-checked modern
seed at `-O0`. Each runs one translation, so faster C compilation can
outweigh the extra translation time and larger temporary executable.
Both live generations and user programs still use `-O1`.

The runtime supplies byte input, bounded storage, output, diagnostics and program entry. The source build trusts the snapshot, Python reader and loader, GCC, runtime and host utilities. The reader assumes the exact declarations of this snapshot, including one fallible function and integer matches. It cannot check programs or translate arbitrary compiler revisions. Binary reproducibility, logical correctness and independence from the host C implementation are separate milestones.

## Reproduction

Run `./nabla test` and `bash tests/bootstrap/independent.sh`. The latter exports
from a tree without Git history or legacy files, moves the kit and rebuilds
with Git, Rust and Python blocked on PATH. It checks the installed compiler
against the released C, runs a native program and checks scalar IR. It also
tests missing and modified snapshots and a compilable edit to the C seed.
To record a digest in Bash, use `set -o pipefail` before
`./nabla emit-c compiler/main.nbl | sha256sum` and check the exit status.
Record the Git revision and tool versions with the digest.

## Standalone release

`./nabla bootstrap --export DIR` writes a new directory after verification.
Inside it, `sh rebuild.sh --verify` compiles the released C, reproduces it
from expanded Nabla and compares two further generations. Both generations
also build the IR tool. See the [kit instructions](../../bootstrap/kit.md).
This path trusts the distributed C and runtime. It needs neither Python nor
a previous checkout. Treat the archive as executable code. Keep generated
files outside version control.

Pass `--seed DIR/nablac` before a driver command to use a trusted executable
instead of the snapshot reader. This still builds both live generations and
uses the Python module loader. The seed must understand the live source.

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
`./nabla --previous test` with Rust in a checkout containing the pinned history to
rebuild from the earlier revision's own driver, compiler, standard library,
loader and runtime. This path also verifies the C digest of that compiler
on its own expanded input. No network access is required.

| Snapshot | Source revision |
| --- | --- |
| bootstrap/previous.nbl | `3a57e06e4de44c6a064645fbe8495dfc5d7f517e` |
| bootstrap/modern.nbl | `b0eb1c003294d930dcc2b0927ef9086639c6bbcf` |

Run `bash tests/bootstrap/compare.sh` with Rust, Git, tar and both revisions
available locally. The script reconstructs both snapshots and compares the
C emitted for the normalized modern snapshot by the archived compiler and
the disposable reader. It then compares the live compiler C from the default
build, the historical build and the exported kit. The printed SHA-256 covers
that live C. It can change when the compiler source changes.

The snapshots strip trailing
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

Run `./nabla bootstrap --previous` with Rust, Git, tar and local history containing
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
