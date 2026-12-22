# From mathematical intent to execution

**Proposal.** Elaborate a contract and explicit algorithm into typed IR, expose a graph of operators, optimize under declared obligations and lower through MLIR toward LLVM or WGSL. Keep an independent interpreter for comparison. Require each proposed boundary to establish an invariant and provide a failing example. See the [architecture experiments](../design.md).
See the [checked IR design and Nabla experiment](../research/checked-ir.md) for proposed graph invariants, verifier interfaces and a short-circuit lowering test.


For heat flow, a PDE needs initial and boundary conditions. A finite difference stencil with forward Euler adds grid spacing, step size and stability assumptions. Record the approximation relation before optimizing the stencil.

## Three ways to run a kernel

1. Let a compiler schedule a pure map when dependencies allow it.
2. Offer an explicit parallel loop with target and workgroup hints.
3. Allow direct control of shader indexing, buffer access and synchronization.

```nabla
kernel add(a: read Buffer<f32>, b: read Buffer<f32>, c: write Buffer<f32>)
    workgroup(256, 1, 1)
{
    let i = global_id.x;
    if i < c.len { c[i] = a[i] + b[i]; }
}
```

Require equal lengths, disjoint writable storage and sufficient dispatch coverage. Test zero length and 257 elements. Check device limits, barriers, address spaces and transfer lifetimes. Reordering a floating-point reduction needs explicit permission. Report the realized schedule and unsupported targets.

Explore a wgpu runtime for compute and visualization shared by a REPL, notebooks and compiled programs. Keep plotting and device IO visible. Try modules with scoped imports, explicit exports and locked dependencies. Consider a C ABI first for interoperability. Rich Rust and C++ integration remains open.
