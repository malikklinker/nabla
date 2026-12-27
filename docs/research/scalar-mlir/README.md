# Can the emitted scalar block feed stock MLIR?

**Measured.** Yes for the [pure, total i64 subset](../../../spec/scalar-ir.md)
on one x86-64 Linux CPU toolchain. The [bridge](bridge.py) reads the text
from [the compiler printer](../../../compiler/ir_print.nbl). It knows no
fixture names or source expressions. The [harness](check.py) adds only a
caller and an external [decimal printer](report.c) to the translated functions.
This is a disposable experiment. The native compiler still emits C.

## Reproduce

From the repository root, use the usual bootstrap tools plus Python 3.10+
and Debian `mlir-19-tools` on PATH. Tested on base
`fa954710b432850779633592c7c0ab40cda7c1af` with Python 3.12.14, GCC 14.2.0
and Debian 1:19.1.7-3+b1 ([LLVM 19.1.7](https://github.com/llvm/llvm-project/releases/tag/llvmorg-19.1.7)).
The normal build and tests need no MLIR installation.

```sh
set -o pipefail
export PATH="/usr/lib/llvm-19/bin:$PATH"
dir=docs/research/scalar-mlir
mlir-opt --version
./nabla emit-ir examples/scalar.nbl | python3 "$dir/bridge.py" | mlir-opt
python3 -B "$dir/check.py"
```

The CLI builds its IR tool with the second current compiler. For the first,
[first.sh](first.sh) repeats the [pinned bootstrap](../../../nabla) through
`first.c`, including the digest check. It builds the IR tool and native
program with that compiler. The harness requires identical emitted text,
then tests each generation separately. It feeds the complete translated
module to `mlir-opt --convert-to-llvm --reconcile-unrealized-casts` with
verification enabled and passes that stdout to `mlir-cpu-runner`.
Native `decimal` and JIT `report` print each signed i64 on its own line.
Only successful runs with exactly the expected rows count.

## What must be preserved?

**Inferred.** The reader accepts the printer's single-block form with
distinct named parameters, consecutive temporaries, earlier operands and a
final return. It renames parameters separately from temporaries and helper
values. It checks signed constant bounds and resolves each reference in
the current function before publishing any text.

- The i64 `arith.addi`, `subi` and `muli` operations omit `nsw` and `nuw`.
  Their low 64 bits give the required residue. For example, the sum of
  INT64_MAX and 1 must be negative in the next comparison.
- `arith.cmpi` uses signed ordering and equality or inequality. Logical
  operations test against zero before combining i1 values. Bitwise AND
  on 2 and 1 would give 0 despite two true inputs. Zero-extension
  (`arith.extui`) makes a true result 1 even when used in arithmetic.
- Eager evaluation is valid only because every operand is pure and total.
  Evaluating both sides of `0 && put(65)` would print A. The source
  compiler rejected that case with E120 and empty stdout. Calls, branches,
  effects and general Nabla syntax stay outside this reader.

## Observations

**Measured.** Both generations matched Python and native execution on
1,216 JIT results each. The [existing corpus](../../../tests/ir/corpus.py)
contributes 17 functions × 64 pairs. Two additional functions use a wrapped
sum in a comparison and multiply a comparison by 256 before adding a logical
value. The eight inputs include both signed extrema, zero and ±2^32.
Python evaluates the source cases independently of either IR, reducing
integers modulo 2^64 before signed observations and at the result.

| Case | Observed signed i64 |
| --- | ---: |
| Folded INT64_MAX + 1 | -9223372036854775808 |
| 2^32 × 2^32 | 0 |
| (INT64_MAX + 1) < 0 | 1 |
| flags(2, 2^32) | 257 |

**Controls.** Replacing the emitted folded minimum with zero changed its JIT
result to 0. Reversing the emitted operands for 2^32 minus 0 changed
+4294967296 to −4294967296. Both changes
preserve the low byte. Six malformed edits failed before lowering, covering
an out-of-range constant, undefined and non-final returns, a numbering gap,
a self-reference and wrong arity. An unknown i64 opcode failed separately
as unsupported. An empty stream supplies no functions and is unsupported.

**Limits and next question.** These observations trust the harness, host
toolchain and JIT. The first-generation recipe can drift from the driver.
The two compiler paths share a frontend. The text carries no evidence of
source provenance or effects, and these examples establish no general
equivalence, target ABI or backend choice. Could a consumer of the
[checked frozen snapshot](../checked-ir.md) reproduce the same operand
edges without relying on printer syntax? First compare a noncommutative
expression and a deliberately swapped operand after resetting the builder.

## Can the checked snapshot supply the edges directly?

**Measured.** On the same MLIR 19.1.7 toolchain, run the optional check from
the repository root with the PATH above.

```sh
python3 -B docs/research/scalar-mlir/frozen.py
```

The two probes now share [the existing freeze step](../../../tests/ir/frozen/freeze.nbl).
It parses the fixed two-parameter fixture, type checks its expression, lowers
into the real builder and copies the live instructions and return by value.
The [verifier](../../../tests/ir/frozen/verify.nbl) checks these references.
The [Nabla adapter](adapter.nbl) takes only `CheckedSnapshot`. It walks
`inspect_snapshot`, maps parameters to `%pN`, temporaries to `%vN`, and
emits stock MLIR directly from each live step and the return reference.
The scalar printer and Python text bridge are outside this path.

The [control](frozen.nbl) lowers `(y - x) * x + y` once. It swaps the first
step's left and right references in a copy and submits that copy to the same
verifier. Both snapshots pass. Both produce valid MLIR. At x = 4294967296
and y = 1 the difference survives multiplication, addition and return.

| First MLIR operation after the zero helper | Before reset | After writing 66, 67, 68 | Low byte |
| --- | ---: | ---: | ---: |
| `arith.subi %p1, %p0` | 4294967297 | 4294967297 | 1 |
| `arith.subi %p0, %p1` | -4294967295 | -4294967295 | 1 |

The [harness](frozen.py) requires identical MLIR before and after reuse and
across generations. It batches functions by renaming only their symbols.
Each phase goes separately through the LLVM conversion and CPU runner above.
Only the native reference compiles the swapped source. Independent Python
integer formulas use signed residues at the result and before signed
observations. Both generations matched all 20 × 64 results per phase,
including every current scalar opcode, both parameter returns, a folded
minimum, and a wrapped sum compared with zero.

**Limits.** The original three-slot bound excludes two of the 17 corpus
bodies. Both failed with status 2 and empty output. The skipped call
`0 && put(65)` also failed with empty output. Both compilers rejected
[passing a raw snapshot](unchecked.nbl) with E020. The fixture accepts
only the fixed header and pure total scalar expressions. The `swap` suffix
is a probe command. There is no new source syntax or dependency for normal
builds. This relies on the existing verifier, compiler and host assumptions
plus the experimental adapter and JIT for these observations. The changed
results show sensitivity to operand order. Structural acceptance alone
cannot detect a wrong translation. No general equivalence, effect handling
or backend choice follows. A next independent control could change only a
valid return reference while leaving every instruction intact.
