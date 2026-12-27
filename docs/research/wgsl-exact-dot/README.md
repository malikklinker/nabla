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

## Initial wgpu-native measurements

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

## Independent execution with Dawn and Tint

Dawn and wgpu-native agreed on every output word, including tags, with the
same SwiftShader Vulkan driver. This changes the WGSL frontend while keeping
the software adapter fixed. The two executions share the driver and fixtures.

From the repository root, use the Python and C++ prerequisites above plus
Node and npm. This path needs no Python wgpu package. The optional
[Dawn Node binding](https://dawn.googlesource.com/dawn/+/refs/heads/main/src/dawn/node/)
ships a native binary. Install it in a fresh directory outside the checkout.

```sh
prefix=$(mktemp -d)
npm install --prefix "$prefix" --ignore-scripts --no-audit --no-fund webgpu@0.6.2
check=docs/research/wgsl-exact-dot/check.py
# Use your own Vulkan ICD path, or omit VK_DRIVER_FILES for normal discovery.
VK_DRIVER_FILES=/usr/lib/chromium/vk_swiftshader_icd.json \
  python3 "$check" --dawn "$prefix/node_modules/webgpu"
```

On Debian 13 x86-64 at base `67f8e87b85ac8c1b58ea6dde3b39a9e05332d8ea`,
with Python 3.12.14, g++ 14.2.0, Node v24.22.3 and Chromium 156.0.8078.79,
Dawn reported Google SwiftShader (`swiftshader-device-subzero-`, driver
5.0.0, fallback adapter). The [v0.6.2 package source](https://github.com/dawn-gpu/node-webgpu/tree/v0.6.2/third_party)
pins Dawn at `77f9a9aa5f7180958480de17680c61a84c006842`. The run trusts the
published package. The Linux x64 `dist/linux-x64/dawn.node` SHA-256 was
`ab18a659f8325e874ea45c80347b64336d7f748601102753d2bc669fdecfd710`.

[The Node runner](dawn.mjs) requests Vulkan and enables Dawn's
[`dump_shaders` option](https://github.com/dawn-gpu/node-webgpu/tree/v0.6.2#usage).
The check requires the original WGSL bytes in the dump and two SPIR-V
generator markers naming Google Tint Compiler. This diagnostic format is
specific to the tested build. Each pipeline specializes `narrow_control`
(0 then 1), dispatches 1,114 workgroups and copies its result to a fresh
staging buffer. Only mapped bytes go back to Python for comparison.
No decimal results or expected answers pass through JavaScript.

The [native wgpu path](https://github.com/gfx-rs/wgpu#tracking-the-webgpu-and-wgsl-draft-specifications)
uses Naga. For comparison, run the first section's Vulkan command with
wgpu-py 0.31.1 and wgpu-native 27.0.4.0, omitting `--dawn`. Both that run
and the OpenGL llvmpipe run matched Dawn byte for byte. Each path checks
all signed 96-bit results and tags before reporting success.

| Bytes hashed | SHA-256 | Differences from exact |
| --- | --- | ---: |
| Packed input | `3aedf0b23b5b14babb368b1b6e82b582d5ab25bd228bfcd7288bae8369e4e857` | — |
| Exact readback | `bbba7f66cbc157a179bf0f6cf513205e5d5de43a633820897328ce536aa89f8e` | 0 / 1114 |
| Narrow readback | `ff862515f2f94e97c1bbe73a4d7ceaee6e6d94aa6584e7cd980c172a211fa5dd` | 45 / 1114 |

All narrow results matched signed reduction modulo 2^64. These hashes
identify this sample. The per-case checks remain the acceptance criterion.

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

**Next experiment.** Repeat both paths with the same fixtures on a physical
Vulkan GPU. Record the adapter and driver, then compare the tagged
readbacks, especially across carry chains and cancellation.
