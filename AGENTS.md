# Working agreement

Read SPEC.md before editing. The pilot provides a small executable reference for compiler experiments. Keep the reference independent of optimized implementations.

- Work within the assigned files. Preserve unrelated edits.
- If the task leaves a semantic choice open that affects observable results, show a distinguishing input and recommend a choice. Continue independent work.
- Keep the original acceptance tests intact. Add a regression case for each bug.
- For a transformation, state preconditions, the behavior preserved and a case where applying it would be wrong.
- Run bash tests/check.sh from the repository root. Report what ran, what failed and what remains unverified. Never describe passing examples as a proof.
- Leave a short handoff with changed paths, commands, remaining risks and the next independently testable step.

For architectural work, see [the research workflow](docs/design.md). For task prompts, see [the Codex workflow](docs/workflow.md).

## Compiler tasks

Read [the bootstrap spec](spec/README.md) and [task dependencies](spec/tasks.md). Run `./nabla test` from the root. This includes the independent pilot. Preserve existing fixtures. Add a compile-pass or compile-fail case per grammar change and compare both generations. Report any seed-only restrictions and new trust assumptions. Keep generated C and binaries out of version control.
