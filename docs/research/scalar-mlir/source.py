"""Optional source-to-diamond check. Run from the repository root."""
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from check import HERE, jit_module, literal, pairs, run
from diamond import expect

DIAMOND = Path("tests/ir/diamond")
CHOOSE = (DIAMOND / "native_effects.nbl").read_text().split("fn main()")[0]

# Native and the probe get exactly the same choose function. Specify each
# expected path and signed result independently of either compiler output.
cases = {
    "original": (CHOOSE, lambda x, y: ("L", y) if y else ("R", x)),
    "inverted": (CHOOSE.replace("if (y)", "if (!y)"),
                 lambda x, y: ("R", x) if y else ("L", y)),
    "forward": (CHOOSE.replace("result = y;", "result = !(y);")
                .replace("var result = x;", "var result = y;").replace("if (y)", "if (x)"),
                lambda x, y: ("L", int(y == 0)) if x else ("R", y)),
    "assigned": (CHOOSE.replace('emit("R");', 'emit("R"); result = !x;'),
                 lambda x, y: ("L", y) if y else ("R", int(x == 0))),
}


def build(work):
    for path in Path("compiler").glob("*.nbl"):
        shutil.copy(path, work)
    shutil.copy(DIAMOND / "verify.nbl", work)
    for name in ("diamond", "source_probe"):
        shutil.copy(HERE / f"{name}.nbl", work)
    shutil.copy(HERE / "diamond_unchecked.nbl", work / "unchecked.nbl")
    caller = ["fn main() -> i64 {"]
    caller.extend(f"decimal(choose({literal(x)}, {literal(y)})); put(10);" for x, y in pairs)
    caller.append("return 0; }")
    for name, (source, _) in cases.items():
        (work / f"{name}.nbl").write_text(source + "\n".join(caller))
    run("bash", HERE / "first.sh", work, "source", *cases)
    run(os.environ.get("CC", "cc"), "-shared", "-fPIC", HERE / "report.c",
        "-o", work / "report.so")


def check(work):
    build(work)
    calls = [("d0", x, y) for x, y in pairs]
    first = {}
    for generation in ("first", "second"):
        probe = work / f"{generation}.source_probe"
        for name, (source, oracle) in cases.items():
            function = run(probe, data=source)
            if generation == "first":
                first[name] = function
            else:
                expect(f"{name} MLIR across generations", function, first[name])
            rows = [oracle(x, y) for x, y in pairs]
            expected = "".join(f"E{arm}J{value}\n" for arm, value in rows)
            expect(f"{name} native", run(work / f"{generation}.{name}"), expected)
            expect(f"{name} JIT", jit_module(function, calls, work / "report.so"), expected)

        # Valid native programs outside this fixed shape must fail before emission.
        for source, error in [
            (CHOOSE.replace("result = y;", "result = 0 && put(65);"), "pure i64 expression"),
            (CHOOSE.replace("if (y)", "if (x + y)"), "parameter or one negation"),
            (CHOOSE.replace('emit("R");', 'emit("L");'), "wrong fixed write"),
        ]:
            result = subprocess.run([probe], text=True, input=source, capture_output=True)
            if result.returncode != 1 or result.stdout or error not in result.stderr:
                raise SystemExit(f"unexpected probe rejection: {result}")
        print(f"{generation}: {len(cases) * len(pairs)} source rows matched native, JIT and Python")


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        check(Path(directory))
