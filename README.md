# ∇ Nabla

Nabla is an experimental scientific computing language built around a question. Can we specify what a computation must achieve, choose an algorithm separately, and check that optimized kernels still meet the original contract?

The proposed compiler uses MLIR to lower typed operations toward LLVM and WGSL. A reference interpreter would provide a way to check backend results. Proof checking and a wgpu runtime are research goals.

## Language design

Start with the [pre-research vision](docs/vision.md), then read the [error handling walkthrough](docs/language/errors.md) and [research questions](docs/research/open-questions.md). The first compiler milestone is a self-hosting bootstrap. The following standalone experiment can serve as an independent reference.

## Dot product pilot

The [dot product specification](SPEC.md) separates two obligations. Equal vector lengths make the operation well-typed. Returning the exact sum of products makes the implementation correct. A program that always returns zero could pass the first check and fail the second.

This repository starts with a specification and acceptance tests. The interpreter and compiler are future work.

1. Review the [architecture questions](docs/design.md) and [working agreement](AGENTS.md).
2. Use the [three Codex task prompts](docs/workflow.md) to review the spec, implement the reference evaluator and independently check it.
3. Run `bash -n tests/check.sh` to check the harness syntax. Once the first implementation adds `dot.cpp`, run `bash tests/check.sh` from the repository root.
