"""Check source spans directly against the original generic program bytes."""
import json
import os
import subprocess
import sys


def reject(source, code, token=None, first=False):
    data = source.encode()
    result = subprocess.run([sys.argv[1]], input=data, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE,
                            env=dict(os.environ, NABLA_DIAGNOSTICS="1"))
    if result.returncode != 1:
        raise AssertionError((source, result.returncode, result.stderr))
    diag = json.loads(result.stderr)
    if token is None:
        if diag["code"] != code:
            raise AssertionError((source, diag, code))
        return
    start = (data.index if first else data.rindex)(token.encode())
    if (diag["code"], diag["start"], diag["end"]) != (code, start, start + len(token)):
        raise AssertionError((source, diag, code, token))


prefix = """type A { n: i64 }
type B { n: i64 }
fn identity<T>(x: T) -> T := x;
fn main() -> i64 := """
reject(prefix + "identity<i64>(1, 2);", "E021", "identity")
reject(prefix + "identity<A>(B(1)).n;", "E020", "B(1)")
reject(prefix + "identity(1);", "E070", "identity")
reject("""type A { n: i64 }
fn invalid<T>(x: T) -> i64 := x;
fn main() -> i64 := invalid<A>(A(1));""", "E020", "x")

add = "fn add(x: i64, y: i64) -> i64 := x + y;\n"
mul = "fn mul(x: i64, y: i64) -> i64 := x * y;\n"
register = "impl Binary<i64> using add;\n"
register_mul = "impl Binary<i64> using mul;\n"
reduce_fn = "fn reduce<T: Binary>(x: T, y: T) -> T := combine(x, y);\n"
main = "fn main() -> i64 := reduce<i64>(2, 3);\n"
reject(add + reduce_fn + main, "E080")
# Later registrations cannot change evidence at an earlier call.
reject(add + reduce_fn + main + register, "E080")
reject(add + mul + register + register_mul + reduce_fn + main, "E081")
reject(add + mul + register + reduce_fn + main.replace("<i64>", "<i64 using mul>"), "E082")
reject(add + register + register + reduce_fn + main, "E083")
reject("fn add(x: i64) -> i64 := x;\n" + register + reduce_fn + main, "E084")
reject("""type A { n: i64 }
type B { n: i64 }
fn merge(x: A, y: B) -> A := x;
impl Binary<A> using merge;
fn main() -> i64 := 0;
""", "E084")
reject("""type A { n: i64 }
type B { n: i64 }
fn merge(x: A, y: A) -> B := B(x.n + y.n);
impl Binary<A> using merge;
fn main() -> i64 := 0;
""", "E084")

map_fn = "fn map<T>(x: T, f: (T) -> T) -> T := f(x);\n"
reject(map_fn + """fn main() -> i64 {
    var bias = 2;
    return map<i64>(3, |n| n + bias);
}""", "E090", "bias")
reject(map_fn + "fn main() -> i64 := |n| n;", "E091", "|", first=True)
reject(map_fn.replace("f(x)", "x") + "fn main() -> i64 := 0;", "E092")
reject("type Item { code: i64 }\n" + map_fn +
       "fn main() -> i64 := map<i64>(1, |n| Item(n));", "E020", "Item(n)")

# Replaying an earlier template must not expose later declarations.
reject("""fn early<T>(x: T) -> i64 := later(x);
fn later(x: i64) -> i64 := x;
fn main() -> i64 := early<i64>(1);""", "E010")
reject("""fn id<T>(x: T) -> T := x;
fn early<T>(x: T) -> T := id<Later>(x);
type Later { n: i64 }
fn main() -> i64 := early<Later>(Later(1)).n;""", "E023")

# Constrained specialization must not leak combine_alias into a later unconstrained one.
reject(add + register + reduce_fn + """fn bad<T>(x: T, y: T) -> i64 := combine(x, y);
fn main() -> i64 := reduce<i64>(1, 2) + bad<i64>(3, 4);""", "E010", "combine")

# Constrained specialization must not leak implementation forwarding into an unconstrained caller.
reject(add + mul + register + register_mul + reduce_fn + """fn open<T>(x: T, y: T) -> T := reduce<T>(x, y);
fn main() -> i64 := reduce<i64 using add>(1, 2) + open<i64>(3, 4);""", "E081")

# Shrinking frame after a later template must still hide declarations after the earlier one.
reject("""fn early<T>(x: T) -> i64 := mid(x);
fn mid(x: i64) -> i64 := x;
fn late<T>(x: T) -> i64 := mid(x);
fn main() -> i64 := late<i64>(1) + early<i64>(2);""", "E010", "mid", first=True)

# Unused local diagnostic must keep the first specialization's span across later replays.
reject("""fn first<T>(x: T) -> T { let unused_first = 1; return x; }
fn second<T>(x: T) -> T { let unused_second = 2; return x; }
fn main() -> i64 := first<i64>(1) + second<i64>(2);""", "E062", "unused_first")

# Unused local in a concrete function must not be overwritten by a later specialization.
reject("""fn concrete() -> i64 { let unused_concrete = 1; return 0; }
fn spec<T>(x: T) -> T { let unused_spec = 2; return x; }
fn main() -> i64 := concrete() + spec<i64>(1);""", "E062", "unused_concrete")
