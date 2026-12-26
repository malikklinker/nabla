"""Compare compiled text_find against bytes.find in one bounded input stream."""

import itertools
import random
import subprocess
import sys


def cases():
    # Exhaust short binary strings, including overlaps and both byte orders.
    words = [bytes(w) for n in range(8) for w in itertools.product((0, 255), repeat=n)]
    needles = [w for w in words if len(w) <= 5]
    yield from itertools.product(words, needles)

    yield b"aaxxbabababab", b"ababab"  # right half matches before the left
    yield b"ax" + b"b" * 120 + b"a" + b"b" * 63, b"a" + b"b" * 63
    yield b"abcabcabdabcabd", b"abcabd"
    yield b"a" * 255, b"a" * 126 + b"b"
    yield b"a" * 254 + b"b", b"a" * 126 + b"b"
    for byte in range(256):
        yield bytes((255, byte, 0, byte, 0)), bytes((byte, 0))

    rng = random.Random(713)
    for alphabet in (2, 5, 256):
        for _ in range(512):
            value = bytes(rng.randrange(alphabet) for _ in range(rng.randrange(256)))
            start = rng.randrange(len(value) + 1)
            yield value, value[start:rng.randrange(start, len(value) + 1)]
            yield value, bytes(rng.randrange(alphabet) for _ in range(rng.randrange(100)))


pairs = list(cases())
data = b"".join(bytes((len(v), len(p))) + v + p for v, p in pairs)
out = subprocess.run([sys.argv[1]], input=data, stdout=subprocess.PIPE, check=True).stdout
if len(out) != len(pairs):
    sys.exit(f"expected {len(pairs)} results, received {len(out)}")
for (value, needle), result in zip(pairs, out):
    expected = value.find(needle)
    if result - 1 != expected:
        sys.exit(f"{value!r}.find({needle!r}): expected {expected}, got {result - 1}")
