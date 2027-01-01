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
    "fn call() -> i64 := call();",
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

# A conditional is opt-in even in a mixed, imported unit. Include this output
# in the comparison between generations without requiring stock MLIR tools.
conditional = Path("tests/ir/returns.nbl").read_bytes()
dep.write_bytes(conditional)
unit.write_text("use dep;\n" + valid)
output = emit()
assert output.count(b"cf.cond_br") == 4 and output.count(b"func.return") == 9
assert b"arith.cmpi ne, %arg_flag, %zero : i64" in output
assert b"^yes:\n  func.return %arg_left : i64\n^no:\n  func.return %arg_right : i64" in output
assert b"arith.subi %arg_v0, %arg_put : i64" in output
sys.stdout.buffer.write(output)
ordinary = subprocess.run([sys.executable, "tools/modules.py", "--check", ir, unit],
                          capture_output=True)
assert ordinary.returncode == 1 and not ordinary.stdout and b"expression body" in ordinary.stderr

# The former nested negative is now valid. Check both recursive siblings,
# including a split with no scalar definitions and the block depth boundary.
unit.write_text("use dep;")
prefix = "fn bad(x: i64) -> i64 { "
branch = "if (x) { return x; } "
split = branch + "else { return 1; }"
nested = branch + "else { " + split + " }"
chain = branch + "else { "
dep.write_text(prefix + nested + " }")
assert emit().count(b"cf.cond_br") == 2
dep.write_text("fn both(x: i64) -> i64 { if (x) { " + split +
               " } else { if (!x) { return x + 1; } else { return !x; } } }" +
               "fn deep(x: i64) -> i64 { " + chain * 256 + "return x;" + " }" * 257)
output = emit()
assert output.count(b"cf.cond_br") == 259 and output.count(b"func.return") == 261
for function in output.split(b"func.func ")[1:]:
    names = [line.strip().split()[0] for line in function.splitlines()
             if b" = " in line or line.startswith(b"^")]
    assert len(set(names)) == len(names)
sys.stdout.buffer.write(output)
ordinary = subprocess.run([sys.executable, "tools/modules.py", "--check", ir, unit],
                          capture_output=True)
assert ordinary.returncode == 1 and not ordinary.stdout and b"E120" in ordinary.stderr

# Former negatives now supported, including a single continuing arm,
# parameter assignment and a second split after an omitted else.
for body in [chain + chain + "let t = x; return t; } }",
             "let y = x; if (y) { return x; } else { return 0; }",
             chain + chain + "while (x) { return 0; } return x; } }",
             branch + "return 0;", branch + branch + "else { return 0; }",
             *(chain * depth + arm + " }" * depth for depth in (1, 2)
               for arm in ("var t = x; return t;", "x = 2; return x;"))]:
    dep.write_text(valid + prefix + body + " }")
    output = emit()
    assert b"func.return %arg_x : i64" in output
    sys.stdout.buffer.write(output)

dep.write_text(prefix + "while (x) { return x; } return 0; }")
output = emit()
assert output.count(b"cf.br ^loop") == 1 and b"^yes:\n  func.return %v0 : i64" in output
sys.stdout.buffer.write(output)

# Earlier expression and immutable block bodies are callable even in nested arms.
# Keep the matching negatives below with an ineligible block callee.
call_sites = [
    "if (0) { if (good()) { return x; } else { return 1; } } else { return 2; }",
    *(chain + chain + arm + " } }" for arm in [
        "return good();", "var t = x; t = good(); return t;",
        "while (x) { return good(); } return x;",
    ]),
    "if (good()) { return x; } else { return 0; }",
    "while (x) { return x; } return good();",
    branch + "else { return good(); }",
]
immutable = "fn good() -> i64 { let n = 1; return n; }\n"
for helper in (valid, immutable):
    for body in call_sites:
        dep.write_text(helper + prefix + body + " }")
        output = emit()
        assert output.count(b"func.call @nabla_good() : () -> i64") == 1
        sys.stdout.buffer.write(output)

valid = "fn good() -> i64 { var n = 1; return n; }\n"
for body in [chain + chain + "return load64(x,0); } }",
             "if (x) { return load64(x,0); } else { return 0; }",
             branch + "else { return bytes_new(8); }",
             chain + chain + "return bytes_get(x,0); } }",
             "if (x) { return bytes_get(x,0); } else { return 0; }",
             branch + "else { return bytes_len(8); }"]:
    dep.write_text(valid + prefix + body + " }")
    output = emit()
    assert b"func.call @n_" in output
    sys.stdout.buffer.write(output)

# Even a malformed final arm must leave no *partial function* in raw output
# and no bytes at all from the wrapper.
too_deep = chain * 257 + "return x;" + " }" * 257
for body in [
    too_deep,
    chain + "if (x) { return x; } }",
    chain + split + " return 1; }",
    branch + "else if (x) { return 1; } else { return x; }",
    "if (0) { if (good()) { return x; } else { return 1; } } else { return 2; }",
    *(chain + chain + arm + " } }" for arm in [
        "", "return x", "return missing;", "return good();", "return 0 && put(65);",
        "var t = x; t = good(); return t;", "while (x) { return good(); } return x;", "defer put(65); return x;",
    ]),
    "if (good()) { return x; } else { return 0; }",
    "if (0 && put(65)) { return x; } else { return 0; }",
    "if (x) { defer put(65); return x; } else { return 0; }",
    "while (x) { return x; } return good();",
    "if (x) {} else { return 0; }",
    branch,
    branch + "else { return 0; } return 1;",
    *(branch + "else { " + arm + " }" for arm in [
        "", "return good();", "return 1 || put(65);",
        "return missing;", "return x", "return 1; return x;", "put(65); return 1;",
        "x = 0 && good(); return x;", "var t = x; t = t + put(65); return t;",
        "return " + "!" * 257 + "x;",
    ]),
]:
    dep.write_text(valid + prefix + body + " }")
    failed = subprocess.run(["tools/emit-mlir", frontend, unit], capture_output=True)
    assert failed.returncode == 1 and not failed.stdout and str(dep).encode() in failed.stderr, body
    if body == too_deep:
        assert b"block nesting limit" in failed.stderr
    raw = subprocess.run([frontend], input=dep.read_bytes(), capture_output=True)
    assert raw.returncode == 1 and raw.stdout.endswith(b"}\n") and b"@nabla_bad" not in raw.stdout, body

# Both sides of a join carry only outer assignable declarations. Check
# sequential writes, preserved aliases, and a single-predecessor join.
dep.write_bytes(Path("tests/ir/joins.nbl").read_bytes())
output = emit()
assert output.count(b"cf.br") == 9 and output.count(b"\n^join") == 5
assert b"arith.subi %arg_y, %v0 : i64" in output
assert b"cf.br ^join3(%arg_x, %arg_y, %arg_flag, %v0, %v1 :" in output
assert b"cf.br ^join3(%arg_x, %arg_y, %arg_flag, %v2, %v3 :" in output
assert b"arith.subi %v7, %v8 : i64\n  %v10 = arith.addi %v9, %arg_x : i64" in output
sys.stdout.buffer.write(output)
ordinary = subprocess.run([sys.executable, "tools/modules.py", "--check", ir, unit],
                          capture_output=True)
assert ordinary.returncode == 1 and not ordinary.stdout and b"E120" in ordinary.stderr

# No assignable inputs, empty arms, a zero-instruction assignment,
# and a comment between an intrinsic-hiding destination and '='.
dep.write_text("""
fn empty() -> i64 { if (0) {} else {} return 0; }
fn swap(x: i64, y: i64) -> i64 {
    var put = x;
    if (y) { let copy = put; put // old value saved
        = y; y = copy; }
    return put - y;
}
""")
output = emit()
assert output.count(b"cf.br ^join\n") == 2 and b"^join:\n" in output
assert b"cf.br ^join1(%arg_x, %arg_x, %arg_y :" in output
assert b"cf.br ^join1(%arg_x, %arg_y, %arg_x :" in output
sys.stdout.buffer.write(output)
