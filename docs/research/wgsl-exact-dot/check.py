"""Standalone differential test for dot.wgsl. Run from the repository root."""
import argparse
import hashlib
import os
from pathlib import Path
import random
import struct
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
MIN = -(1 << 31)
MAX = (1 << 31) - 1


def fixtures():
    yield [], []
    yield [MIN] * 2, [MIN] * 2  # 2^63
    yield [MIN] * 16, [MIN] * 16
    yield [MIN] * 16, [MAX] * 16
    yield [-1, 1], [1, 1]  # carry through two words
    yield [-1, 65536], [1, 65536]  # middle word wraps before carry-in
    yield [131071], [131071]  # base-65536 middle carry of two
    yield [MAX] * 16, [MAX] * 8 + [-MAX] * 8  # large prefix, exact zero
    yield [MIN] * 16, [MIN] * 8 + [MAX] * 8  # near cancellation
    edges = [MIN, MIN + 1, -65536, -1, 0, 1, 65535, 65536, MAX]
    for a in edges:
        for b in edges:
            yield [a], [b]

    rng = random.Random(0xD07)
    for _ in range(1024):
        n = rng.randrange(17)
        yield [rng.randint(MIN, MAX) for _ in range(n)], [
            rng.randint(MIN, MAX) for _ in range(n)
        ]


def reference(cases):
    """Require the unchanged CLI and an unbounded integer oracle to agree."""
    answers = []
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / "dot"
        subprocess.run([os.environ.get("CXX", "g++"), "-std=c++17", "-O2",
                        HERE.parents[2] / "dot.cpp", "-o", exe], check=True)
        for a, b in cases:
            args = [",".join(map(str, v)) for v in (a, b)]
            result = subprocess.run([exe, *args], capture_output=True, check=True)
            exact = sum(x * y for x, y in zip(a, b, strict=True))
            if result.stdout != f"{exact}\n".encode() or result.stderr:
                raise AssertionError((args, exact, result.stdout, result.stderr))
            answers.append(exact)
    return answers


def pack(a, b):
    # Signed packing supplies the raw bits. Nonzero padding exposes overreads.
    return struct.pack("<I32i", len(a), *a, *([1] * (16 - len(a))),
                       *b, *([1] * (16 - len(b))))


def run_wgpu(data, count):
    import wgpu
    from wgpu.backends import wgpu_native
    from wgpu.utils import get_default_device
    from wgpu.utils.compute import compute_with_buffers

    print("wgpu", wgpu.__version__, "wgpu-native", wgpu_native.lib_version_info)
    print(get_default_device().adapter.info)
    shader = (HERE / "dot.wgsl").read_text()
    for narrow in (0, 1):
        yield compute_with_buffers(
            {0: data}, {1: 16 * count}, shader,
            constants={"narrow_control": narrow}, n=count,
        )[1]


def run_dawn(data, count, package):
    # Keep mapped bytes separate from Dawn's diagnostic text on stdout.
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "readbacks.bin"
        result = subprocess.run(["node", HERE / "dawn.mjs", package, path],
                                input=data, stdout=subprocess.PIPE, check=True)
        output = path.read_bytes()
    if (HERE / "dot.wgsl").read_bytes() not in result.stdout:
        raise AssertionError("missing unchanged WGSL in Dawn dump")
    if result.stdout.count(b"; Generator: Google Tint Compiler;") != 2:
        raise AssertionError("expected two Tint SPIR-V dumps")
    print("Dawn dumped the original WGSL and two Tint SPIR-V modules")
    size = 16 * count
    if len(output) != 2 * size:
        raise AssertionError(f"expected {2 * size} bytes, got {len(output)}")
    return output[:size], output[size:]


def compare(cases, answers, narrow, output):
    mismatches = 0
    for k, ((raw, tag), exact) in enumerate(zip(
            struct.iter_unpack("<12sI", output), answers, strict=True)):
        got = int.from_bytes(raw, "little", signed=True)
        expected = (exact + 2**63) % 2**64 - 2**63 if narrow else exact
        if tag != k + 1 or got != expected:
            raise AssertionError((narrow, k, cases[k], tag, got, expected))
        mismatches += got != exact
    if narrow and not mismatches:
        raise AssertionError("signed 64-bit control did not expose a mismatch")
    print(f"{'signed 64-bit control' if narrow else 'exact'}: "
          f"{mismatches}/{len(cases)} differ from C++ and Python, "
          f"readback sha256 {hashlib.sha256(output).hexdigest()}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dawn", type=Path, metavar="PACKAGE",
                        help="use the installed webgpu package directory with Node")
    args = parser.parse_args()
    cases = list(fixtures())
    answers = reference(cases)
    data = b"".join(pack(a, b) for a, b in cases)
    print("input sha256", hashlib.sha256(data).hexdigest(), flush=True)
    outputs = (run_dawn(data, len(cases), args.dawn) if args.dawn
               else run_wgpu(data, len(cases)))
    for narrow, output in zip((False, True), outputs, strict=True):
        compare(cases, answers, narrow, output)
