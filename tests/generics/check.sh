# Sourced after build_compiler. Isolate fixture variables from other suites.
(
    set -euo pipefail
    dir=tests/generics
    for case_name in pass map evidence mismatch capture-type; do
        python3 tools/specialize.py "$dir/$case_name.nbl" > "$tmp/$case_name.nbl"
    done
    grep -Fq '// identity<i64>(0)' "$tmp/pass.nbl"
    [[ $(grep -c '^fn specialized' "$tmp/pass.nbl") == 4 ]]
    printf 'identity<T>(x)ABCD' > "$tmp/expected"
    printf 'AB' > "$tmp/map.expected"
    python3 tools/specialize.py "$dir/map.nbl" > "$tmp/repeated.nbl"
    cmp "$tmp/map.nbl" "$tmp/repeated.nbl"
    for compiler in "$tmp/first" "$tmp/second"; do
        translate "$compiler" "$tmp/pass.nbl"
        "$tmp/program" > "$tmp/actual"
        cmp "$tmp/expected" "$tmp/actual"
        translate "$compiler" "$tmp/map.nbl"
        "$tmp/program" > "$tmp/actual"
        cmp "$tmp/map.expected" "$tmp/actual"
        translate "$compiler" "$tmp/evidence.nbl"
        "$tmp/program" > "$tmp/actual"
        [[ ! -s $tmp/actual ]]
        for negative in mismatch capture-type; do
            if "$compiler" < "$tmp/$negative.nbl" > /dev/null 2>"$tmp/err"; then
                echo "accepted invalid types in $negative" >&2
                exit 1
            fi
            grep -q '^E001 .*type' "$tmp/err"
        done
    done
    reject() {
        printf '%s\n' "$1" > "$tmp/invalid.nbl"
        if python3 tools/specialize.py "$tmp/invalid.nbl" > "$tmp/out" 2>"$tmp/err"; then
            echo "accepted $1" >&2
            exit 1
        fi
        [[ ! -s $tmp/out ]]
        grep -Fq "$2" "$tmp/err"
    }
    id='fn id<T>(x: T) -> T := x;'
    reject "$id fn main() -> i64 := id(1);" 'expected explicit generic call'
    reject "$id fn main() -> i64 := id<U>(1);" 'expected type declared'
    reject "$id fn main() -> i64 := id<i64,U>(1);" 'expected >'
    reject "fn main() -> i64 := id<i64>(1); $id" 'used before definition'
    reject 'fn id<T>(x: T) -> T := id<T>(x);' 'generic names in template bodies'
    reject "$id" 'unused generic function'
    reject "fn put<T>(x: T) -> T := x;" "only ordinary functions"
    map='fn map<T>(x: T, f: (T) -> T) -> T := f(x);'
    reject 'fn map<T>(x: T, f: (T) -> T) -> T := f;' 'expected nonescaping map'
    reject 'fn main() -> i64 { let b = 1; return |n| n + b; }' 'only appear as an inline'
    reject "$map fn main() -> i64 { var b = 1; return map<i64>(2, |n| n + b); }" 'live immutable'
    reject "$map fn main() -> i64 { if (1) { let b = 1; } return map<i64>(2, |n| n + b); }" 'live immutable'
    reject "$map fn main() -> i64 { let b = 1; return map<i64>(2, |b| b + b); }" 'conflicts'
    reject "$map fn main() -> i64 { let b = 1; let c = 2; return map<i64>(2, |n| b + c); }" 'only one capture'
    reject "$map fn main() -> i64 := map<i64>(2, other);" 'expected value and inline closure'
    add='fn add(x:i64,y:i64)->i64 := x+y; impl Binary<i64> using add;'
    mul='fn mul(x:i64,y:i64)->i64 := x*y; impl Binary<i64> using mul;'
    reduce='fn reduce<T: Binary>(x:T,y:T)->T := combine(x,y);'
    main='fn main()->i64 := reduce<i64>(2,3);'
    reject "$add $mul $reduce $main" 'ambiguous Binary evidence: add, mul'
    reject "$reduce $main" 'missing Binary evidence for i64'
    reject "$add $reduce fn main()->i64 := reduce<i64 using mul>(2,3);" 'unregistered Binary'
    reject "$add impl Binary<i64> using add;" 'duplicate Binary'
    reject "fn neg(x:i64)->i64 := 0-x; impl Binary<i64> using neg;" 'wrong Binary implementation signature'
    pair='type A { n:i64 } type B { n:i64 } fn pick(x:A,y:A)->A := x; impl Binary<A> using pick;'
    reject "$pair $reduce fn main()->i64 := reduce<B>(B(1),B(2)).n;" 'missing Binary evidence for B'
    echo 'Explicit generic specialization passed'
)
