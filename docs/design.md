# Architecture research

The following boundaries are hypotheses. Start with one operation and reuse existing MLIR dialects until a concrete example requires another representation.

| Stage | Question to answer | Evidence |
| --- | --- | --- |
| Contract | What results are admissible? | Exact equation, domain and error cases |
| Algorithm | Which steps compute that result? | Loop invariant and arithmetic bounds |
| Typed representation | Which operations are well-formed? | Rejected mismatched dimensions |
| Operator graph | Which dependencies constrain scheduling? | Before and after graphs with explicit effects |
| Optimization | When does a rewrite preserve the contract? | Preconditions and a counterexample outside them |
| Execution | Do the reference, LLVM and WGSL paths agree? | Identical fixtures and a stated comparison rule |

## Later MLIR experiment

Can a fixed-length dot product lower through existing MLIR operations without losing the pilot's exact arithmetic?

Read the [MLIR Toy lowering tutorial](https://mlir.llvm.org/docs/Tutorials/Toy/Ch-5/) and [Arith dialect reference](https://mlir.llvm.org/docs/Dialects/ArithOps/). Record the LLVM revision, show the widening step and run the verifier on a minimal module. Test two copies of the minimum signed 32-bit integer dotted with themselves. The sum exceeds signed 64-bit range. Distinguish verifier acceptance from execution support on a target.

If a backend lacks the required width, document the limitation and compare emulation with a narrower input domain. Changing the domain changes the contract. Keep floating-point reductions separate until rounding, reassociation and exceptional values have explicit semantics.

## Recording decisions

For each unresolved design question, start a short proposal under `docs/`. Include the question, a motivating program, alternatives, relevant primary sources, a reproducible experiment and remaining uncertainties. Label claims as measured, inferred or proposed. Record the maintainer's decision and PR link when resolved. Update the relevant spec and regression cases together.
