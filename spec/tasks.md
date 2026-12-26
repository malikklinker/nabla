# Bootstrap work queue

Use one task per branch. IDs below are dependencies, not a schedule. Independent tasks can start together against the same main revision. Coordinate changes to the interfaces between compiler modules through one integrator.

| ID | Needs | Scope | Acceptance test |
| --- | --- | --- | --- |
| B0 | Done | Pinned snapshot reader, Nabla compiler, C runtime | Two generations emit identical C and pass the same programs |
| B1 | Done | tests/diagnostics, source diagnostics catalog | Snapshot E001 offsets for invalid input, malformed types and overflow. Distinguish C errors from source errors |
| B2 | Done | tests/numeric, independent oracle | Generate deterministic i64 arithmetic cases including wraparound and compare both generations with exact arithmetic reduced to 64 bits |
| B3 | Done | bootstrap/runtime.h and runtime fixtures | Implement bounded byte storage and checked indexing. Reject past-end access and oversized growth |
| B4 | Done | Cursor locations | Preserve offsets through comments. Report E001 line, column and code without exposing temporary C paths |
| B5a | Done | Scoped symbol table | Reject shadowing, unknown names, wrong arity and uninitialized reads before GCC |
| B5b | Done | Expression tree with source spans | Preserve spans across lowering. Verify left-to-right evaluation and short-circuiting with observable effects |
| B6 | Done | Modules, nominal records, enums and match | Compile imported Span. Reject import cycles, type confusion and missing variants |
| B7 | Done | Typed errors and cleanup | Inject read and parse failures. Release every acquired resource exactly once |
| B8 | Done | [Explicit specialization, immediate callbacks and Binary](specialization.md) | Specialize map, reject ambiguous evidence and escaping captures |
| B9 | B7, B8 | [Hosted arena and stale borrow checks](arena.md), [lexical regions and byte references](regions.md), general references, allocators and unsafe pointers | Reject stale arena borrow. Run two simultaneous allocations. Audit unchecked paths |
| B10 | Done | [Compile-time expressions and reflection](comptime.md) | Compute array layout and reject a compile-time read from stdin |
| B11 | B9, B10 | [Shared scanner operations and previous-stage rebuild](../docs/bootstrap/strategy.md#previous-stage-rebuild), bundled std imports and stdlib migration | Replace seed byte intrinsics where practical. Rebuild through the previous compiler and compare conformance |

## Remaining bootstrap work

- B9 has a [hosted arena](arena.md) with checked generations and owner validation. The compiler rejects known stale borrows and supports lexical regions. General lifetime analysis, exclusive references and unsafe access rules remain open.
- B11 uses a [frozen compiler](../docs/bootstrap/strategy.md#rebuild-through-a-pinned-compiler) by default. Compiler state, symbol headers, individual bindings and expression nodes have declared layouts. The compiler imports [std.names](names.md). Raw handles remain. [Vectors](vector.md), [text views](text.md) and [interned strings](interner.md) are available to clients.
- [Binding tests](../tests/bindings/check.sh) cover scope reuse, imported specializations, full name pools and diagnostic spans. Binary registrations share storage with signatures.
- [Signatures and parameters](../compiler/signatures.nbl), specialization records, type headers and members, tree headers and deferred calls now use named layouts. The native suite checks the last of 250 parameters with two Binary implementations.
- The [scalar backend](scalar-ir.md) and constant folder operate on typed integer expressions. Scalar lowering now builds a bounded instruction block before printing. The native compiler still replays template bodies and emits C while processing declarations.
- First, [verify a frozen scalar function](../docs/research/checked-ir.md#alternatives-and-next-experiment), including its return operand and independence from builder resets. Then represent conditional control flow before supporting effects in scalar IR. Test a skipped right operand with observable output and a taken operand that runs exactly once.

The [B8 experiment](generics.md) exercises single-value map, immutable captures and Binary evidence. Keep it as a separate reference for the native subset.

## Bootstrap evolution

Keep current compiler source compatible with the frozen Nabla compiler. Add syntax to the compiler and fixtures before using it in compiler source. Verify both stages before advancing the pin. Never patch generated C to make the fixed point pass.
