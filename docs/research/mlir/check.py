"""Check fixed-size specializations of dot.mlir against Python integers."""
from pathlib import Path
from random import Random
from subprocess import PIPE, run

kernel = Path(__file__).with_name("dot.mlir").read_text()
low, high = -(2**31), 2**31 - 1


def cases():
    yield [low] * 2, [low] * 2
    yield [low] * 16, [low] * 16
    yield [low] * 16, [high] * 16
    yield [low] * 4, [low, low, high, high]
    yield [3, -2], [-1, 2]
    rng = Random(19)
    for n in range(17):
        a = [rng.randint(low, high) for _ in range(n)]
        b = [rng.randint(low, high) for _ in range(n)]
        yield a, b


def run_comparison(a, b, expected):
    # Specialize the static shape only. memref.dim supplies the loop bound.
    ty = f"memref<{len(a)}xi32>"
    source = kernel.replace("memref<2xi32>", ty) + f"""
memref.global "private" constant @a : {ty} = dense<{a}>
memref.global "private" constant @b : {ty} = dense<{b}>
func.func @main() -> i32 {{
  %a = memref.get_global @a : {ty}
  %b = memref.get_global @b : {ty}
  %got = func.call @dot(%a, %b) : ({ty}, {ty}) -> i128
  %want = arith.constant {expected} : i128
  %eq = arith.cmpi eq, %got, %want : i128
  %ok = arith.extui %eq : i1 to i32
  return %ok : i32
}}
"""
    lowered = run(
        ["mlir-opt", "--convert-scf-to-cf", "--convert-to-llvm",
         "--reconcile-unrealized-casts"],
        input=source, text=True, check=True, stdout=PIPE,
    )
    result = run(
        ["mlir-cpu-runner", "-e", "main", "-entry-point-result=i32"],
        input=lowered.stdout, text=True, check=True, stdout=PIPE,
    )
    return result.stdout.strip()


for count, (a, b) in enumerate(cases(), 1):
    expected = sum(x * y for x, y in zip(a, b, strict=True))
    if run_comparison(a, b, expected) != "1":
        raise SystemExit(f"expected {expected} for {a} dot {b}")
    print(f"N={len(a)} matched {expected}")

# 2**66 and zero agree in the low 64 bits. The comparison must distinguish them.
if run_comparison([low] * 16, [low] * 16, 0) != "0":
    raise SystemExit("failed to reject a truncated answer")
print(f"{count} exact results matched and the truncated answer was rejected")
