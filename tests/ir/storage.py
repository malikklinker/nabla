"""Hosted calls, eligibility and diagnostics without requiring LLVM."""
import os
from pathlib import Path
import subprocess
import sys

ir, frontend, directory, native = sys.argv[1:]
unit = Path(directory) / "host.nbl"
dep = Path(directory) / "effects.nbl"
unit.write_text("use effects;")
command = ["tools/emit-mlir", frontend, unit]
env = dict(os.environ, NABLA_LIBRARY="1", NABLA_DIAGNOSTICS="1")
dep.write_bytes(Path("tests/ir/storage.nbl").read_bytes())
output = subprocess.check_output(command)
for name, signature in [(b"bytes_new", b"i64"), (b"load64", b"i64, i64"),
                        (b"store64", b"i64, i64, i64"), (b"bytes_len", b"i64"),
                        (b"bytes_resize", b"i64, i64"), (b"bytes_get", b"i64, i64"),
                        (b"bytes_set", b"i64, i64, i64")]:
    assert output.count(b"func.func private @n_" + name + b"(" + signature + b") -> i64") == 1
    assert b"func.call @n_" + name + b"(" in output
assert b"memref" not in output
gate = output.split(b"@nabla_gate(")[1].split(b"\n}")[0]
assert gate.count(b"cf.cond_br") == 2
assert gate.index(b"\n^rhs") < gate.index(b"@n_load64") < gate.rindex(b"\n^rhs")
assert gate.rindex(b"\n^rhs") < gate.index(b"@n_store64") < gate.index(b"@n_bytes_new")
assert gate.index(b"@n_bytes_new") < gate.index(b"@nabla_difference") < gate.index(b"\n^logic")
sys.stdout.buffer.write(output)

# Existing word-only units retain their original three declarations.
dep.write_text("fn old()->i64 := load64(bytes_new(8),0);")
old = subprocess.check_output(command)
assert old.count(b"func.func private") == 3 and b"@n_bytes_len" not in old

for call in ("bytes_new(1)", "load64(1,0)", "store64(1,0,1)", "bytes_len(1)",
             "bytes_resize(1,8)", "bytes_get(1,0)", "bytes_set(1,0,1)"):
    for body in (f":= {call};", f"{{ {call}; return 0; }}"):
        source = f"fn f()->i64 {body}".encode()
        result = subprocess.run([ir], input=source, env=env, capture_output=True)
        assert result.returncode == 1 and not result.stdout and b"E120" in result.stderr, body

# Even a syntactically skipped operation disqualifies its enclosing body.
# A subsequent pure function with a similar spelling remains callable.
prefix = "fn id(x:i64)->i64 := x;\n"
for body in [
    ":= bytes_new(x);", ":= id(0 && load64(x,0));", ":= store64(x,0,1);",
    "{ let a=bytes_new(x); let b=id(a); return b; }",
    "{ if (load64(x,0)) { return 1; } return 2; }",
    "{ if (1) { return 1; } else { return load64(x,0); } }",
    "{ store64(x,0,x); return x; }",
    ":= 1 || bytes_len(1);", ":= id(0 && bytes_get(x,0));",
    "{ store64(1,0,2); bytes_resize(1,8); return 0; }",
    "{ let v=0 && bytes_resize(x,0); return v; }",
    "{ if (1) { return x; } else { return bytes_set(x,0,0); } }",
]:
    dep.write_text(prefix + "fn prior(x:i64)->i64 " + body + "fn effect(x:i64)->i64 " + body +
                   "fn load64x(load64:i64)->i64 := load64; fn ok()->i64 := load64x(1);")
    output = subprocess.check_output(command)
    assert b"func.call @nabla_load64x(" in output
    unit.write_text("use effects; fn bad()->i64 := 1 || effect(0);")
    failed = subprocess.run(command, capture_output=True)
    assert failed.returncode == 1 and not failed.stdout and b"E120" in failed.stderr, body
    unit.write_text("use effects;")

published = subprocess.check_output([frontend], input=prefix.encode())
diagnostics = [
    ":= bytes_new();", ":= 0 && load64(1);", ":= store64(1,2,3,4);",
    "{ store64(1,0); return 0; }", "{ bytes_new(0,1); return 0; }",
    "{ load64(1); return 0; }", "{ let load64=1; return load64(1,0); }",
    "{ store64(1,0,2); return missing; }",
    ":= bytes_len();", ":= 1 || bytes_resize(1);", "{ bytes_get(1,0,1); return 0; }",
    "{ bytes_set(1,0); return 0; }", "{ let bytes_get=1; return bytes_get(1,0); }",
]
unsupported = [
    "{ store64(1,0,2) + 1; return 0; }", "{ id(1); return 0; }",
    "{ bytes_resize(1,8) + 1; return 0; }", ":= 1 || bytes_len(put(1));",
    ":= load64(1, put(0));",
]
for tail in diagnostics + unsupported:
    source = (prefix + "fn bad()->i64 " + tail).encode()
    dep.write_bytes(source)
    raw = subprocess.run([frontend], input=source, env=env, capture_output=True)
    assert raw.returncode == 1 and raw.stdout == published, tail
    failed = subprocess.run(command, capture_output=True)
    assert failed.returncode == 1 and not failed.stdout and str(dep).encode() in failed.stderr, tail
    if tail in unsupported:
        assert b"E120" in raw.stderr, tail
    else:
        expected = subprocess.run([native], input=source, env=env, capture_output=True)
        assert expected.returncode == 1 and raw.stderr == expected.stderr, tail
