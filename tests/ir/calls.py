"""Exercise the opt-in call boundary with each live generation, without LLVM."""
from pathlib import Path
import subprocess
import sys


ir, frontend, directory = sys.argv[1:]
work = Path(directory)
unit = work / "calls.nbl"
dep = work / "helpers.nbl"
command = ["tools/emit-mlir", frontend, unit]
prefix = """fn zero() -> i64 := 0;
fn diff(x: i64, y: i64) -> i64 := x - y;
fn mix(x: i64, y: i64) -> i64 := diff(diff(y, x), zero());
"""
dep.write_text("module shared;\n" + prefix)
unit.write_text("use helpers;\nfn main() -> i64 := mix(1, 2) || 0;")
output = subprocess.check_output(command)
assert b"""  %v0 = func.call @nabla_diff(%arg_y, %arg_x) : (i64, i64) -> i64
  %v1 = func.call @nabla_zero() : () -> i64
  %v2 = func.call @nabla_diff(%v0, %v1) : (i64, i64) -> i64
  func.return %v2 : i64""" in output
assert output.count(b"func.call") == 4
sys.stdout.buffer.write(output)
ordinary = subprocess.run([sys.executable, "tools/modules.py", "--check", ir, unit],
                          capture_output=True)
assert ordinary.returncode == 1 and b"E120" in ordinary.stderr and b"@mix" not in ordinary.stdout

# Fill the existing tree with calls, including a result for every leaf.
# Each nested call must keep its own range of argument slots across growth.
expr = "zero()"
for _ in range(13):
    expr = f"diff({expr},{expr})"
unit.write_text("use helpers;")
dep.write_text(prefix + f"fn full() -> i64 := {expr}; fn after() -> i64 := zero();")
output = subprocess.check_output(command)
assert output.count(b"func.call") == 3 + 16383 + 1
assert b"func.return %v16382 : i64" in output
assert output.endswith(b"%v0 = func.call @nabla_zero() : () -> i64\n  func.return %v0 : i64\n}\n")
sys.stdout.buffer.write(output)

# Former negatives now need a real branch, even for a constant left.
for body in ("mix(1, 0 && (1 + !zero()))", "1 || (zero() && 1)", "1 && zero()"):
    dep.write_text(prefix + f"fn lazy() -> i64 := {body};")
    output = subprocess.check_output(command)
    lazy = output.split(b"@nabla_lazy()")[1]
    assert lazy.count(b"cf.cond_br") == lazy.count(b"\n^logic") == 1
    assert lazy.index(b"\n^rhs") < lazy.index(b"func.call @nabla_zero") < lazy.index(b"\n^logic")
    if " || " in body:
        assert b"arith.andi" in lazy
    sys.stdout.buffer.write(output)

# Fill the tree with calls whose leaf arguments are guards.
full = "zero() && zero()"
for _ in range(12):
    full = f"diff({full},{full})"
dep.write_text(prefix + f"fn full() -> i64 := {full};")
output = subprocess.check_output(command)
assert output.count(b"cf.cond_br") == 4096 and b"func.return %v16382 : i64" in output
sys.stdout.buffer.write(output)

# The eligibility scan must not diagnose a later deep operand ahead of put.
dep.write_text(prefix + "fn bad() -> i64 := put(0) && " + "1+" * 260 + "1;")
failed = subprocess.run(command, capture_output=True)
assert failed.returncode == 1 and not failed.stdout and b"E120" in failed.stderr

for body in ("mix(1, load64(0, 0))", "(1 && zero()) || load64(0,0)"):
    dep.write_text(prefix + f"fn bad() -> i64 := {body};")
    output = subprocess.check_output(command)
    assert b"func.call @n_load64(" in output
    sys.stdout.buffer.write(output)

# The frontend may stream the complete prefix. The wrapper publishes none.
published = subprocess.check_output([frontend], input=prefix.encode())
for tail in [
    "fn bad() -> i64 := bad();",
    "fn bad() -> i64 := later(); fn later() -> i64 := bad();",
    "fn bad() -> i64 := diff(1);",
    "fn bad() -> i64 := zero(1);",
    "fn bad() -> i64 := mix(zero(), put(1));",
    "fn bad() -> i64 := mix(1, bytes_get(0, 0));",
    "fn bad() -> i64 := mix(1, 0 && (1 + !put(65)));",
    "fn bad() -> i64 := 1 || (zero() && bad());",
    "fn bad() -> i64 := 1 && zero(1);",
    "fn bad() -> i64 := (1 && zero()) || bytes_get(0,0);",
    "fn bad() -> i64 { var x = 1 && zero(); if (x || zero()) { x = x && zero(); } return x || put(1); }",
    "fn bad() -> i64 := comptime(zero());",
    "fn bad() -> i64 { if (zero()) { return zero(); } else { return bad(); } }",
    "fn bad() -> i64 { defer zero(); return zero(); }",
    "fn bad() -> i64 := !" + expr + ";",
]:
    dep.write_text(prefix + tail)
    result = subprocess.run(command, capture_output=True)
    assert result.returncode == 1 and not result.stdout and str(dep).encode() in result.stderr, tail[:80]
    raw = subprocess.run([frontend], input=dep.read_bytes(), capture_output=True)
    assert raw.returncode == 1 and raw.stdout == published, tail[:80]

for tail in [
    "fn spin(x: i64) -> i64 { while (x) {} return x; } fn bad() -> i64 := spin(1);",
    "fn spin(x: i64) -> i64 { while (x) {} return x; } fn bad() -> i64 := 0 && spin(1);",
    "fn effect(x: i64) -> i64 := put(x); fn bad() -> i64 := effect(1);",
    "fn id<T>(x: T) -> T := x; fn bad() -> i64 := id<i64>(1);",
]:
    dep.write_text(prefix + tail)
    result = subprocess.run(command, capture_output=True)
    assert result.returncode == 1 and not result.stdout and b"E120" in result.stderr, tail

# Even an expression body cannot override the hosted arena effect.
dep.write_text("// @nabla-arena-v1\nfn arena_alloc(x:i64)->i64:=x; fn bad()->i64:=arena_alloc(1);")
result = subprocess.run(command, capture_output=True)
assert result.returncode == 1 and not result.stdout and b"E120" in result.stderr

# The condition sees the current loop arguments. Each arm forwards its
# own call result, and the backedge preserves the joined value.
dep.write_text(prefix + """fn walk(x: i64, n: i64) -> i64 {
    var y = diff(x, n);
    while (diff(n, zero()) > 0) {
        if (y) { y = mix(n, y); } else { y = diff(n, x); }
        n = diff(n, 1);
    }
    return mix(y, n);
}
""")
output = subprocess.check_output(command)
assert b"%v5 = func.call @nabla_diff(%v2, %v4)" in output
assert b"cf.br ^join2(%v1, %v2, %v8 :" in output and b"cf.br ^join2(%v1, %v2, %v9 :" in output
assert b"cf.br ^loop1(%v10, %v14, %v12 :" in output
assert b"func.call @nabla_mix(%v3, %v2) : (i64, i64) -> i64\n  func.return %v15 :" in output
sys.stdout.buffer.write(output)

# A valid standalone block need not be callable. Even a dead arm, a
# parameter write, or an unmodified var disqualifies the whole declaration.
for body in [
    "var t=x; return t;",
    "x=x; return x;",
    "if (0) { if (x) { x=1; return x; } } return x;",
    "if (1) { return x; } else { var t=x; return t; }",
    "if (x) {} else { if (0) { while (0) {} } } return x;",
]:
    source = prefix + "fn guarded(x:i64)->i64 {" + body + "}\n"
    published = subprocess.check_output([frontend], input=source.encode())
    dep.write_text(source + "fn bad()->i64 := 1 || guarded(0);")
    raw = subprocess.run([frontend], input=dep.read_bytes(), capture_output=True)
    assert raw.returncode == 1 and raw.stdout == published, body
    failed = subprocess.run(command, capture_output=True)
    assert failed.returncode == 1 and not failed.stdout and b"E120" in failed.stderr, body

# Do not mark the declaration while checking the other arm, or publish it
# before the final read, return and resource checks have succeeded.
published = subprocess.check_output([frontend], input=prefix.encode())
for arm, code in [
    ("return 0 && helper(x);", b"E120"),
    ("return 1 || put(x);", b"E120"),
    ("let t=x; return x;", b"E062"),
    ("", b"E061"),
    ("return " + "!" * 257 + "x;", b"E001"),
]:
    dep.write_text(prefix + "fn helper(x:i64)->i64 { if (1) { return zero(); } else { "
                   + arm + " } } fn bad()->i64 := helper(0);")
    raw = subprocess.run([frontend], input=dep.read_bytes(), capture_output=True)
    assert raw.returncode == 1 and raw.stdout == published, arm
    failed = subprocess.run(command, capture_output=True)
    assert failed.returncode == 1 and not failed.stdout and code in failed.stderr, arm

dep.write_text("// @nabla-arena-v1\nfn arena_alloc(x:i64)->i64 { let t=x; return t; }"
               "fn bad()->i64:=arena_alloc(1);")
failed = subprocess.run(command, capture_output=True)
assert failed.returncode == 1 and not failed.stdout and b"E120" in failed.stderr

# Resolve imported helpers through both body forms. Even a constant left
# operand keeps the nested block call and its arguments on the RHS edge.
dep.write_text(prefix + """fn pick(x:i64)->i64 {
    if (x) { let t = diff(x,1); return t; }
    let t = zero(); return t;
}
fn wrap(y:i64)->i64 { let t = pick(y); return t; }
""")
unit.write_text("use helpers; fn main()->i64 := 0 && wrap(zero());")
output = subprocess.check_output(command)
main = output.split(b"func.func @nabla_main()")[1]
assert main.index(b"\n^rhs") < main.index(b"call @nabla_zero") < main.index(b"call @nabla_wrap") < main.index(b"\n^logic")
assert output.count(b"func.call @nabla_pick(") == 1
sys.stdout.buffer.write(output)
for expr in ("0 && pick()", "comptime(wrap(0))"):
    unit.write_text(f"use helpers; fn main()->i64 := {expr};")
    failed = subprocess.run(command, capture_output=True)
    assert failed.returncode == 1 and not failed.stdout, expr
