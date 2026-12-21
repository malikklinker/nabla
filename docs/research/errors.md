# Can recovery move out of the algorithm?

**Initial finding.** In the [simulation example](../language/errors.md), translating an error into a public diagnostic can happen after the body. Resource ownership must still be established when acquisition succeeds. Retrying with a smaller step changes the solver and belongs in its visible control flow.

## Primary sources

- Rust Reference at e88e8314 — [try propagation](https://github.com/rust-lang/reference/blob/e88e83147c199adbf35ebf3619278fb20d310037/src/expressions/operator-expr.md#the-try-propagation-expression) returns an Err converted with From. [Drop scopes](https://github.com/rust-lang/reference/blob/e88e83147c199adbf35ebf3619278fb20d310037/src/destructors.md#drop-scopes) release local variables in reverse declaration order when leaving a scope. This keeps calls short. A conversion that only sees the error value cannot distinguish two identical allocation errors without additional context.
- Zig 0.14.1 — [error handling](https://ziglang.org/documentation/0.14.1/#Errors) separates propagation via try from local handling via catch. [errdefer](https://ziglang.org/documentation/0.14.1/#errdefer) registers failure-only cleanup. A successful ownership transfer can therefore skip rollback. [Inferred error sets](https://ziglang.org/documentation/0.14.1/#Inferred-Error-Sets) have documented limitations involving recursion, function pointers and target stability in this version. Test recursive parsers before relying on inference for the bootstrap.

## Distinguishing case

Suppose read, decode and solve can all return the identical OutOfMemory value. The caller wants a stable public error plus the step that failed. The normal body needs three visible exit points in each design.

| Candidate | Where to look for the failing step | What happens when a fourth call is added? |
| --- | --- | --- |
| Result with a conversion per call | Local map or wrapper | Add a label at the call or risk losing context |
| Error union with direct propagation | Return trace if available | Same error set may hide a new origin |
| Checked mapping after the body | Shared mapping plus site information | Require a case if policy differs by site |

**Recommendation to test.** Start with ordinary typed results and short propagation. Retain a diagnostic origin without allocating. Use explicit labels when policy depends on the site. Prototype the trailing mapping as a translation to a helper before adding grammar. Keep public error sets explicit. Test whether reviewers can identify new exits and changed recovery from the signature and a generated list of failure sites.

## Reproducible model

Run this block with Python 3. It models returning an owned failure and draining a cleanup stack before the caller inspects the failure. Each successful acquisition registers exactly one release. The error label represents a fixed identifier.

```python
# Run with Python 3. Models non-resuming propagation and infallible cleanup.
from contextlib import ExitStack

def simulate(fault):
    log = []
    with ExitStack() as scope:
        for site in ("read", "decode", "solve"):
            if site == fault:
                return (site, "oom"), log
            if site != "solve":
                log.append("+" + site)
                scope.callback(log.append, "-" + site)
        return None, log

expected = {
    "read": [],
    "decode": ["+read", "-read"],
    "solve": ["+read", "+decode", "-decode", "-read"],
    None: ["+read", "+decode", "-decode", "-read"],
}
for fault, trace in expected.items():
    failure, log = simulate(fault)
    assert log == trace
    assert failure == ((fault, "oom") if fault else None)
    print(failure, log)
```

**Observed.** All four cases passed. A read failure released nothing. A decode failure released the input. Failure during solve and successful return both released the decoded model before the input. Removing the site from the returned pair collapses three different failures into one indistinguishable value.

This checks cleanup ordering under the model. It does not measure review speed, implement Nabla, simulate actual memory exhaustion or compare compiler performance. The model assumes an independent solution and infallible cleanup. Next test a returned solution borrowing the model, a failed flush during cleanup, and cancellation between acquisition and registration. Decide which exits can carry both a primary and secondary error.
