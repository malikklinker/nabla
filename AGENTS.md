# Working agreement

Read SPEC.md before editing. The goal is a small executable reference for later compiler experiments. Keep the reference independent of optimized implementations.

- Work within the assigned files. Preserve unrelated edits.
- If the task leaves a semantic choice open that affects observable results, show a distinguishing input and recommend a choice. Continue independent work.
- Keep the original acceptance tests intact. Add a regression case for each bug.
- For a transformation, state preconditions, the behavior preserved and a case where applying it would be wrong.
- Run bash tests/check.sh from the repository root. Report what ran, what failed and what remains unverified. Never describe passing examples as a proof.
- Leave a short handoff with changed paths, commands, remaining risks and the next independently testable step.

For architectural work, see [the research workflow](docs/design.md). For task prompts, see [the Codex workflow](docs/workflow.md).
