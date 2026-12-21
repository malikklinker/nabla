# Agent development on Codex Cloud

Start at the [working grammar and semantics](../spec/README.md) and [work queue](../spec/tasks.md). Pin a main commit. Select a task whose dependencies have landed. When adding an error, include a failing source, a structured diagnostic assertion and an editor test if the range or fix changes. Agree on representation and fixtures before changing shared expression nodes. Share a fixture format before coordinating any changes to the driver.

## Task prompts

**Design.** Read AGENTS.md and the task row. Give one accepted program, one rejected program and the observable difference from current behavior. Identify changed contracts, assumptions, failures and effects. Flag open semantic choices for the maintainer. Do not edit.

**Implementation.** Work only in the assigned scope. Reproduce the missing behavior first. Implement the agreed rule and include positive, negative and regression cases. Run ./nabla test. Report the base commit, paths, exact commands, observed output and remaining gaps. Explain changes to trust, unsafe code and dependencies.

**Independent review.** Start fresh from the candidate revision. Check the diff against the approved rule. Try a counterexample the author did not use. Check generated C for host-dependent behavior. Run ./nabla test and compare failures with the base. Report findings with locations, expected and observed results. Leave merging to the maintainer.

## Integration

Merge prerequisite branches first and rerun the full suite on the combined tree. Record changes to the language and tests in the same PR. The [dot product](../SPEC.md) is a separate reference, with its own unchanged acceptance harness. Never assume compiler agreement establishes mathematical correctness.
