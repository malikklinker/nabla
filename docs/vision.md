# Nabla before research

Nabla is a general-purpose systems language for scientific computing. A scientist should be able to write down an equation, manipulate it symbolically, choose a numerical method and inspect the resulting kernel. The same language should let them implement the allocator that backs its buffers.

This is the original design brief. **Commitments** describe what we want to preserve. **Proposals** are ways to get there. All code is illustrative. Record research separately so a future reader can tell which ideas changed and why.

## Commitments

1. Make mathematical notation practical in plain text. Keep a familiar block syntax for imperative programs.
2. Give agents contracts small enough for a human to review. Show changes to assumptions, effects, failure modes and trusted code alongside the result.
3. Make proof checking foundational. Let exploratory, partial and unsafe code coexist with checked definitions through visible boundaries.
4. Use nominal types and a small set of general abstractions. Design them against a serious standard library and a compiler written in Nabla.
5. Keep the successful path of an algorithm readable. Make every failure exit and recovery policy discoverable.
6. Preserve user control over allocation, data layout and kernel execution. Make inferred choices inspectable.

## Reading guide

| Design question | Document |
| --- | --- |
| How does a formula become a program? | [Syntax and notation](language/syntax.md) |
| How do structures, interfaces and units fit together? | [Types](language/types.md) |
| What can a reviewer trust? | [Contracts and logical boundaries](language/contracts.md) |
| Where does recovery live? | [Errors](language/errors.md) |
| Who owns resources across tasks? | [Memory and concurrency](language/resources.md) |
| Can the language extend itself? | [Metaprogramming](language/meta.md) |
| What should scientists be able to build? | [Library and symbolic mathematics](mathematics/library.md) |
| How do computations reach hardware? | [Execution](execution/compilation.md) |
| How little language can compile the compiler? | [Bootstrap](bootstrap/strategy.md) |
| Which choices still need evidence? | [Research agenda](research/open-questions.md) |

## Vocabulary

A **contract** states obligations and guarantees. An **effect** records a kind of observable behavior. A **proof obligation** is a proposition still needing evidence. The **kernel** in proof checking validates evidence. A **compute kernel** is a program dispatched across data. **Elaboration** resolves surface notation and implicit arguments into explicit terms.
