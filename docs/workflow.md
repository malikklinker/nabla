# Codex Cloud workflow

Use a checkout with Bash, diff and a C++17 compiler supporting signed __int128 (GCC or Clang). Run commands from the repository root. The pilot has no package dependencies.

## Your first three tasks

1. Open a design conversation on the current main branch. Paste the design prompt below. Decide whether the proposed behavior in SPEC.md is what you want. Edit the spec if needed and reconcile the tests before implementation.
2. Give a fresh implementation task the approved revision. Inspect the diff and save the candidate on a branch.
3. Start a fresh review on that branch. Give it the actual base and candidate revisions. If the candidate is unavailable in a separate task, attach the diff and base files or use review on the PR. You decide whether to merge.

### Design prompt

Read AGENTS.md and SPEC.md. Do not edit. Teach me the difference between checking dimension compatibility and proving that a program computes a dot product. Trace one accepted and one rejected input. Find any contradictions between tests and spec. End with the smallest decision I need to make and your recommendation.

### Implementation prompt

Implement SPEC.md in dot.cpp using C++17 and the standard library. Start with bash tests/check.sh and report the initial failure. Keep parsing, shape checking and evaluation distinct. Add your own tests separately. Do not edit the supplied checks or spec. Run the checks and show me one trace from input to result, one rejected input, the files changed and any untested assumptions. Stop after this task.

### Independent review prompt

Review the candidate against SPEC.md from scratch. Read the diff, run bash tests/check.sh and invent cases that could distinguish a correct evaluator from one that passes by accident. Check integer promotion, invalid inputs and whether evaluation could begin before shape checking. Report findings by severity with file and line, reproducer, expected and actual behavior. Distinguish observed failures from risks. Do not edit.

## After the first merge

- Add one MLIR path for a fixed length, using existing dialects. Pin one LLVM release. Run the verifier and compare execution with the reference. Study the MLIR Toy tutorial chapters 2 and 5 first.
- Once the input format is stable, run two tasks in parallel. One owns MLIR lowering. The other owns independent differential tests. Give both the same base revision and interface. Rerun the combined suite after integration.
- Try a reduction rewrite. Prove the integer bounds still hold for partial sums. Before adding floats, write down whether reassociation and fused multiply-add are permitted. Ask for a counterexample to each proposed equivalence.
- Move to matrix multiplication, then a GPU path. Introduce a new IR boundary when you can name the invariant it establishes and the test that detects a violation.

For each task log review minutes, defects found, spec changes and integration failures. After three consecutive tasks with reproducible checks and no unapproved semantic changes, try delegating a longer sequence within one module. If review takes longer than implementation, shrink the next task. Keep control of semantics and merges.
