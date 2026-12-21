# Reviewing failure separately from the algorithm

**Commitment.** A reviewer should be able to read the successful computation straight through, spot every early exit and then inspect the recovery policy in one place. Keep a decision local when it changes the mathematics or depends on live resources.

## Candidate syntax

```nabla
pub fn simulate(path: Path) -> RunError!Solution
    effects { IO, Alloc }
{
    let bytes = try read(path);
    let model = try decode(bytes);
    return try solve(model);
}
on error {
    Read(e)      => fail RunError.Input(path, e),
    Decode(e)    => fail RunError.InvalidModel(e),
    Diverged(d)  => fail RunError.Unconverged(d.iterations, d.residual),
    OutOfMemory  => fail RunError.OutOfMemory,
}
```

**Proposal.** Each try has two outcomes. Success produces the value. Failure skips the remaining body, preserves the cause and call site, and transfers to a checked mapping. The mapping may use stable inputs and owned error data. It cannot assume that model exists if read failed. For this example path must stay valid or be copied into owned error data. Specify any allocation that copying requires.

Start with exhaustive, non-resuming error translation. A new possible failure should identify the uncovered case. If two calls return the same error but need different treatment, try labeled call sites or separate helpers. Keep a retry with a smaller time step visible in the algorithm because it changes the numerical method.

## Cleanup and trust

Tie cleanup to acquisition and release in reverse order on every defined exit. A borrowed diagnostic pointing into a released buffer would be invalid. Reject it or preserve the needed data before release. Specify what happens if cleanup itself fails. Cancellation, panic and violated unsafe obligations need separate policies.

An invertibility proof can discharge a mathematical domain condition. It cannot guarantee that a floating-point solve converges or that memory is available. A failed proof search is a diagnostic, distinct from a runtime error.

## Compare before choosing

Try ordinary Result values with short propagation, typed error unions and inferred error effects on the same example. Compare the public error contract, code generated for each failure, diagnostic quality and how many places a reviewer must inspect. Also test an unchanged error forwarded directly, a handler that fails, and an allocator with no memory left to build a diagnostic.

**Open.** Can an editor group error paths without new grammar? Can inferred private errors remain stable across recursion? Which cases need local recovery rather than a shared mapping?
