"""Check loop scope, limits and late failure without an MLIR installation."""
import json
import os
from pathlib import Path
import subprocess
import sys


ir, frontend, directory, native = sys.argv[1:]
unit = Path(directory) / "loops.nbl"
dep = Path(directory) / "cycles.nbl"
unit.write_text("use cycles;")
command = ["tools/emit-mlir", frontend, unit]
env = dict(os.environ, NABLA_LIBRARY="1", NABLA_DIAGNOSTICS="1")
prefix = "fn good(x:i64)->i64 { while (x) { x = 0; } return x; }\n"
published = subprocess.check_output([frontend], input=prefix.encode())


def reject(body, code):
    source = (prefix + "fn bad(x:i64)->i64 {" + body + "}").encode()
    dep.write_bytes(source)
    failed = subprocess.run(command, capture_output=True)
    assert failed.returncode == 1 and not failed.stdout, body
    raw = subprocess.run([frontend], input=source, env=env, capture_output=True)
    assert raw.returncode == 1 and raw.stdout == published, body
    if code == "E002":
        assert failed.stderr == raw.stderr == b"E002 storage: invalid size\n"
        return
    assert str(dep).encode() in failed.stderr and json.loads(raw.stderr)["code"] == code, raw.stderr
    if code != "E120":
        expected = subprocess.run([native], input=source, env=env, capture_output=True)
        assert expected.returncode == 1 and raw.stderr == expected.stderr, (raw.stderr, expected.stderr)


reject("while (1) { return x; }", "E061")  # Never assume a trip.
reject("while (x) { var t=x; x=t; } return t;", "E010")
reject("while (x) { let x=0; } return x;", "E011")
reject("while (0) { var t=t; } return x;", "E012")
reject("let t=x; while (t) { t=0; } return x;", "E013")
reject("while (x) { var t=x; t=0; } return x;", "E062")
reject("while (0 && good(x)) {} return x;", "E120")
for name in ("load64", "bytes_get"):
    dep.write_text(prefix + "fn bad(x:i64)->i64 {while (0) { if (x) { return x; } else { x = " +
                   name + "(x,0); } } return x;}")
    output = subprocess.check_output(command)
    assert f"func.call @n_{name}(".encode() in output
    sys.stdout.buffer.write(output)
for stmt in ("defer put(x);", "return x; x=0;", "region r using x {}"):
    reject("while (0) { if (x) { return x; } else { " + stmt + " } } return x;", "E120")
reject("while (x) {" * 257 + "}" * 257 + "return x;", "E001")

# Fill all 65,536 snapshot slots, then enter a loop at block depth 256.
# The loop itself needs no snapshot. One more live var at the last if
# should exhaust the existing buffer before the body can be published.
chain = "var a0=x;" + "".join(f"var a{i}=a{i-1};" for i in range(1, 256))
outer = chain + "if(x){" * 254 + "var b=a255;"
inner = "if(b){while(x){x=0;}}" + "}" * 254 + "return x;"
dep.write_text(prefix + "fn full(x:i64)->i64 {" + outer + inner + "}")
output = subprocess.check_output(command)
assert output.count(b"cf.cond_br") == 257
sys.stdout.buffer.write(output)
wide = outer + "var c=b;" + inner.replace("if(b)", "if(c)")
reject(wide, "E002")
# Validate a bad predicate before attempting to save the first arm.
reject(wide.replace("if(c)", "if(put(c))").replace("while(x){x=0;}", ""), "E120")

dep.write_bytes(Path("tests/ir/loops.nbl").read_bytes())
output = subprocess.check_output(command)
_, rotate, accumulate, empty = output.split(b"func.func ")
assert b"cf.br ^loop1(%arg_x, %arg_y, %arg_flag :" in rotate
assert b"arith.cmpi ne, %v2, %zero" in rotate
assert b"cf.br ^loop1(%v1, %v0, %v3 :" in rotate
assert b"arith.subi %arg_x, %v0" in rotate  # Pre-loop alias and final x.
# The inner i starts at n each time and drops off the outer edge.
assert b"cf.br ^loop4(%v3, %v4, %v5, %v3 :" in accumulate
assert b"cf.br ^loop4(%v23, %v24, %v27, %v29 :" in accumulate
assert b"cf.br ^loop2(%v31, %v9, %v10 :" in accumulate
assert b"^no2:\n  cf.br ^join1(%v3, %v4, %v5 :" in accumulate
assert empty.count(b"cf.br ^loop\n") == 2 and b"^loop:\n" in empty
assert empty.count(b"cf.br ^loop1\n") == 1 and b"func.return %v2 : i64\n^no1:" in empty
sys.stdout.buffer.write(output)
ordinary = subprocess.run([sys.executable, "tools/modules.py", "--check", ir, unit],
                          capture_output=True)
assert ordinary.returncode == 1 and not ordinary.stdout and b"E120" in ordinary.stderr
