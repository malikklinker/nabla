"""Generate exact boundary cases independently of the bootstrap multiplier."""
import sys
from pathlib import Path

out = Path(sys.argv[1])
limit = 2**63 - 1
types = []
calls = []
expected = []
for fields in (1, 2, 3, 5, 6, 7, 11, 16, 31, 64):
    members = ", ".join(f"x{i}: i64" for i in range(fields))
    record = f"type R{fields} {{ {members} }}"
    types.append(record)
    width = 8 * fields
    last = limit // width
    for count in (1, last // 3, last - 1, last):
        calls.append(f"decimal(array_size(R{fields}, {count})); put(10);")
        expected.append(str(width * count))
    (out / f"oversize-{fields}.nbl").write_text(
        f"{record}\nfn main() -> i64 := array_size(R{fields}, {last + 1});\n"
    )

(out / "limits.nbl").write_text(
    "\n".join([*types, "fn main() -> i64 {", *calls, "return 0;", "}"]) + "\n"
)
(out / "limits.expected").write_text("\n".join(expected) + "\n")
