"""Check scoped MLIR inputs and publication without an MLIR installation."""
import json
import os
from pathlib import Path
import subprocess
import sys


ir, frontend, directory, native = sys.argv[1:]
unit = Path(directory) / "bindings.nbl"
dep = Path(directory) / "locals.nbl"
unit.write_text("use locals;")
command = ["tools/emit-mlir", frontend, unit]

# Two equal expressions still have distinct definitions. Aliases of a
# parameter or earlier result emit nothing. Each arm may independently
# hide an intrinsic and reuse the other's spelling and symbol slot.
dep.write_text("""
fn choose(x: i64, y: i64) -> i64 {
    let left = x - y;
    let right = x - y;
    let saved = (left);
    if (saved) {
        let put = right * saved;
        return put - left;
    } else {
        let put = saved + right;
        return right - put;
    }
}
fn alias(y: i64, x: i64) -> i64 { let left = x; let right = left; return right; }
""")
output = subprocess.check_output(command)
assert [line.strip() for line in output.decode().splitlines()
        if line.startswith(("  %v", "  %zero", "  func.return"))] == [
    "%zero = arith.constant 0 : i64",
    "%v0 = arith.subi %arg_x, %arg_y : i64",
    "%v1 = arith.subi %arg_x, %arg_y : i64",
    "%v2 = arith.muli %v1, %v0 : i64",
    "%v3 = arith.subi %v2, %v0 : i64",
    "func.return %v3 : i64",
    "%v4 = arith.addi %v0, %v1 : i64",
    "%v5 = arith.subi %v1, %v4 : i64",
    "func.return %v5 : i64",
    "%zero = arith.constant 0 : i64",
    "func.return %arg_x : i64",
]
assert b"arith.cmpi ne, %v0, %zero : i64" in output
sys.stdout.buffer.write(output)
ordinary = subprocess.run([sys.executable, "tools/modules.py", "--check", ir, unit],
                          capture_output=True)
assert ordinary.returncode == 1 and not ordinary.stdout and b"E120" in ordinary.stderr

# More instructions than fit in the builder as a whole. Each initializer
# fits individually and overwrites the previous tree and builder slots.
chain = "".join(f"let a{i + 1} = {'!' * 256}a{i};\n" for i in range(104))
dep.write_text("fn reset(x: i64) -> i64 { let a0 = x - 1;" + chain + "return a0 - a104; }")
output = subprocess.check_output(command)
assert output.count(b"arith.extui") == 104 * 256
assert b"%v26626 = arith.subi %v1, %v26625 : i64\n  func.return %v26626 : i64" in output
sys.stdout.buffer.write(output)

# Only six locals are live at a time. Keeping every sibling's mappings
# would overflow the 1 MiB binding stack even with correct lookup keys.
tree = "let a=x;let b=a;let c=b;let d=c;let e=d;let f=e;return f;"
for _ in range(13):
    tree = "if(x){" + tree + "}else{" + tree + "}"
dep.write_text("fn siblings(x:i64)->i64{" + tree + "}")
output = subprocess.check_output(command)
assert output.count(b"func.return %arg_x : i64") == 8192
sys.stdout.buffer.write(output)

env = dict(os.environ, NABLA_LIBRARY="1", NABLA_DIAGNOSTICS="1")
prefix = "const N = 1; fn good() -> i64 { let t = N; return t; }\n"
published = subprocess.check_output([frontend], input=prefix.encode())
split = """fn bad(x: i64) -> i64 {
    let outer = x + N;
    if (1) { let side = outer; return side; } else {
"""


def reject(arm, code):
    source = (prefix + split + arm + " } }").encode()
    dep.write_bytes(source)
    failed = subprocess.run(command, capture_output=True)
    assert failed.returncode == 1 and not failed.stdout and str(dep).encode() in failed.stderr, arm
    raw = subprocess.run([frontend], input=source, env=env, capture_output=True)
    assert raw.returncode == 1 and raw.stdout == published, arm
    assert json.loads(raw.stderr)["code"] == code, (arm, raw.stderr)
    if code not in ("E120", "E061"):
        # Compare exact diagnostic and related declaration spans even
        # when a sibling has already read a name with this spelling.
        expected = subprocess.run([native], input=source, env=env, capture_output=True)
        assert expected.returncode == 1 and raw.stderr == expected.stderr, arm


reject("return side;", "E010")
reject("let t = later; let later = x; return t + later;", "E010")
reject("let side = t; return side;", "E010")  # t ended with good()
reject("let side = side; return side;", "E012")
reject("let side = outer; let side = 0; return side;", "E011")
reject("let side = outer; return x;", "E062")
for name in ("outer", "x", "N", "good"):
    reject(f"let {name} = 0; return {name};", "E011")
dep.write_text(prefix + split + "let side = outer - (good()); return side; } }")
output = subprocess.check_output(command)
assert output.count(b"func.call @nabla_good()") == 1
sys.stdout.buffer.write(output)
for expr in ("load64(x, 0)", "bytes_new(8)"):
    dep.write_text(prefix + split + f"let side = outer - ({expr}); return side;" + " } }")
    output = subprocess.check_output(command)
    assert b"func.call @n_" in output
    sys.stdout.buffer.write(output)
for expr in ("0 && put(65)", "1 || put(65)", "bytes_get(x, 0)", "bytes_len(8)"):
    reject(f"let side = outer - ({expr}); return side;", "E120")
dep.write_text(prefix + split + "let side = x; var t = side; return t; } }")
sys.stdout.buffer.write(subprocess.check_output(command))
reject("let side = x; side = x; return side;", "E013")
reject("N = x; return x;", "E013")
reject("var side = x; side = 1; return x;", "E062")
reject("var side = side; return side;", "E012")
reject("side = x; return x;", "E010")
reject("var side = x; if (x) { var t = side; side = t; } t = x; return side;", "E010")
reject("var side = x; if (x) { var side = x; } return side;", "E011")
dep.write_text(prefix + split + "let side = x; while (side) { return x; } return side; } }")
output = subprocess.check_output(command)
assert b"arith.cmpi ne, %arg_x, %zero" in output
sys.stdout.buffer.write(output)
for tail in ("put(side); return side;",
             "defer put(side); return side;", "while (side) { return put(x); } return side;",
             "return side; let extra = x;"):
    reject("let side = x; " + tail, "E120")
reject("let side = x return side;", "E001")
reject("let side = " + "!" * 257 + "x; return side;", "E001")
reject("let side = 9223372036854775808; return side;", "E050")
reject("let side = comptime(x); return side;", "E100")
reject("let side = x;", "E061")  # The function can fall off the end.
