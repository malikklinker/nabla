"""Exercise the optional scalar frontend without requiring MLIR tools."""
from pathlib import Path
import subprocess
import sys

from corpus import source

ir, frontend, directory = sys.argv[1:]
unit = Path(directory) / "unit.nbl"
dep = Path(directory) / "dep.nbl"


def emit():
    return subprocess.check_output(["tools/emit-mlir", frontend, unit])


unit.write_text("module empty; const N = 42;")
assert emit() == b""
dep.write_text(source)
unit.write_text("use dep;\nfn f(zero: i64, v0: i64, bit0: i64) -> i64 := !(zero - bit0) + v0;\n"
                "fn _mlir_f(v0: i64) -> i64 := v0;\nfn main() -> i64 := 42;")
output = emit()
assert b"func.func @nabla_op0(" in output
# A wrapping test can still happen to return the right bytes with poison.
assert b"overflow" not in output
assert b"func.func @nabla_f(%arg_zero: i64, %arg_v0: i64, %arg_bit0: i64)" in output
assert b"%v0 = arith.subi %arg_zero, %arg_bit0 : i64" in output
assert b"func.func @nabla__mlir_f(" in output and b"func.return %arg_v0 : i64" in output
assert b"func.func @nabla_main()" in output
sys.stdout.buffer.write(output)

# A valid earlier function may have streamed to the private file. Require
# the same rendered error as emit-ir and no bytes on the publication path.
valid = "fn good() -> i64 := 1;\n"
for bad in [
    "fn call() -> i64 := good();",
    "fn skip() -> i64 := 0 && put(65);",
    "fn take() -> i64 := 1 && put(65);",
    "fn either() -> i64 := 1 || put(65);",
    "const Bad = comptime(0 && put(65));",
    "fn block() -> i64 { return 0; }",
    "fn id<T>(x: T) -> T := x;",
    "type Box { x: i64 }",
    "fn unknown() -> i64 := missing;",
    "fn deep() -> i64 := " + "!" * 257 + "0;",
    "fn syntax() -> i64 := 2",
]:
    dep.write_text(valid + bad)
    unit.write_text("use dep;")
    expected = subprocess.run([sys.executable, "tools/modules.py", "--check", ir, unit],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    actual = subprocess.run(["tools/emit-mlir", frontend, unit],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert expected.returncode == actual.returncode == 1, bad
    assert expected.stdout and not actual.stdout, bad
    assert str(dep).encode() in expected.stderr and expected.stderr == actual.stderr, bad
