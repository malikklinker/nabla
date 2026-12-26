# Exact pilot dot products with WGSL u32 words

**Question.** Can a shader preserve the [pilot](../../../SPEC.md) arithmetic
for every equal-length pair of signed i32 vectors of length 0 through 16?
Two copies of −2147483648 dotted with themselves already give 2^63.

**Result.** Three u32 words suffice. The argument below covers all valid
inputs. The execution measurements sample that domain. This standalone
experiment leaves the pilot, compiler and dependency policy unchanged.

## Reproduce from the repository root

Use Python 3.11+ with venv, a GCC or Clang C++17 compiler supporting
`__int128` (default `g++`, or set `CXX`) and a working WebGPU adapter.
The optional Python package is only for this experiment.

```sh
bash tests/check.sh
envdir=$(mktemp -d)
python3 -m venv "$envdir"
"$envdir/bin/python" -m pip install wgpu==0.31.1
check=docs/research/wgsl-exact-dot/check.py
"$envdir/bin/python" "$check"
```

The last command uses the default adapter. These were the two separate
invocations on the test host, which shipped a SwiftShader Vulkan driver
with Chromium and a Mesa software OpenGL driver.

```sh
VK_DRIVER_FILES=/usr/lib/chromium/vk_swiftshader_icd.json "$envdir/bin/python" "$check"
WGPU_BACKEND_TYPE=OpenGL "$envdir/bin/python" "$check"
```

Check the printed adapter identity. Drivers and paths vary by host. Missing
adapter, shader or pipeline validation errors, bad readback or unexpected
control results fail the check. The script has no arithmetic fallback.

## Measured

Base `cdbf9c83829bf1071974d849b747980a9ba2d573`, Debian 13 x86-64,
Python 3.12.14, g++ 14.2.0, [wgpu-py 0.31.1](https://pypi.org/project/wgpu/0.31.1/)
with [wgpu-native 27.0.4.0](https://github.com/gfx-rs/wgpu-native/releases/tag/v27.0.4.0).
The [compute helper](https://github.com/pygfx/wgpu-py/blob/v0.31.1/wgpu/utils/compute.py)
created a shader module and compute pipeline, submitted work and read
back the storage buffer for each variant.

| CPU adapter | Exact mismatches | Signed 64-bit control mismatches |
| --- | ---: | ---: |
| Vulkan, SwiftShader Device (Subzero), Chromium 156.0.8078.79 | 0 / 1114 | 45 / 1114 |
| OpenGL, llvmpipe (LLVM 19.1.7), Mesa 25.0.7 | 0 / 1114 | 45 / 1114 |

These are software shader executions sharing a WGSL frontend. Hardware GPU
execution, browser portability, full spec conformance and speed are untested.

[check.py](check.py) compiles the unchanged [dot.cpp](../../../dot.cpp).
For each generated vector pair it requires CLI success, empty stderr and
byte-for-byte canonical stdout matching Python's unbounded sum of products.
Only then does it dispatch [dot.wgsl](dot.wgsl) and compare all 96 bits
decoded as a signed integer. The CLI owns syntax, range, shape errors and
decimal formatting. Invalid inputs never enter the shader. For example,
`1,2` and `2147483648` must fail validation before shape checking, as
covered by the original acceptance test.

The 90 fixed cases include the empty sum, both extrema, a 9 by 9 boundary
grid, both middle-word carry paths, a digit carry of two and cancellation
after a large prefix. Another 1024 seeded cases exercise random i32 values
and lengths covering 0 through 16. The control sign-extends just the low
64 bits after each addition. Every control result must match independent
signed reduction modulo 2^64, and at least one must disagree with the exact
sum. A final zero can hide an overflowing prefix.

## Arithmetic argument

The [28 November 2026 WGSL Candidate Recommendation Draft](https://www.w3.org/TR/2026/CRD-WGSL-20261128/)
defines concrete integer wraparound and two's complement (§6.2.3), bit
operations (§8.10) and storage layout (§14.4). All runtime integer operations
here use u32 components. Shifts use 16u and unsigned right shifts zero-fill.

1. Interpret bit 31 as the sign. For a negative input take `0u - bits`
   modulo 2^32. Even −2^31 gives magnitude 0x80000000 without signed abs.
2. Split each magnitude into two base B = 2^16 digits held in u32 **before**
   multiplying. Each digit product fits since (B−1)^2 < 2^32. In
   `ll + B(lh + hl) + B² hh`, combine the upper digit of ll and the lower
   digits of lh and hl. This middle total is at most (B−2) + 2(B−1),
   so its carry is at most two. Its low digit and the low digit of ll form
   the low word. The carry plus both upper cross digits and hh gives the
   high word, at most 2^30 since the product is at most 2^62.
3. Append a zero high word. If signs differ, complement all three words
   and add one, including for zero. In `add96` a wrapped sum is smaller
   than the first addend. Check both the middle addition and the incoming
   carry addition. At most one can overflow since two words and one bit
   sum to at most 2^33−1. Discard the carry out of word three.
4. Starting at zero, after k iterations the words therefore encode the
   first k products summed in order modulo 2^96. Every prefix magnitude is
   at most k × 2^62 ≤ 2^66. Signed decoding is unique. The largest sum is
   73786976294838206464 and the smallest is −73786976260478468096
   (16 × −2^31 × (2^31−1)). The positive endpoint needs 68 signed bits.

The host dispatches exactly one single-invocation workgroup per validated
pair. Binding 0 holds little-endian 132-byte records (length and two sets
of 16 raw words with nonzero padding). Binding 1 is separate, with one
16-byte record per invocation (low, middle, high, index plus one). The tag
detects unwritten zeros. No invocation shares writable data. These sizes
and counts are preconditions, not an interface for untrusted buffers.

**Open question.** A narrower domain could simplify arithmetic but would
exclude valid inputs such as the two-term example. Before considering
lowering or a runtime, repeat the unchanged fixtures with an independent
WGSL implementation and compare readbacks, especially across carry chains.
