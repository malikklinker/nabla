# Research agenda

The [design principles](../principles.md) connect the mathematical and systems programming goals.

Start with the [first error handling experiment](errors.md) and the [dependent record and recursion experiment](foundations.md).

Preserve the [original design brief](../vision.md). Record findings separately with primary sources, versions, a distinguishing example, evidence limits and a recommendation that can be challenged.

| Priority | Decision | Experiment |
| --- | --- | --- |
| 1 | [Error handling](../language/errors.md) | Compare propagation, separate mapping and local recovery. Inject a failure at each acquisition and check cleanup. |
| 2 | [Foundations](../language/contracts.md) | Check a dependent record and reject a proof obtained through unrestricted recursion. Identify trusted rules. |
| 3 | [Ownership](../language/resources.md) | Return a reference across arena reset and cancel a task borrowing the arena. Compare diagnostics and annotation cost. |
| 4 | [Bootstrap](../bootstrap/strategy.md) | Write the same lexer fixture for two seed strategies. Measure dependencies and compare reproducibility. |

Then revisit notation conflicts, equality, compile-time IO, module coherence, suspension and GPU constraints. Use the [decision workflow](../design.md) to record which proposals survive. Keep measured results separate from predictions.
