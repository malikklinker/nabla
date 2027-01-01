source tests/ir/frozen/check.sh
source tests/ir/diamond/check.sh
(
    mkdir "$tmp/ir-reuse"
    cp compiler/*.nbl tests/ir/reuse.nbl "$tmp/ir-reuse/"
    python3 tools/modules.py "$tmp/ir-reuse/reuse.nbl" > "$tmp/reuse.nbl"
    python3 tools/modules.py compiler/mlir_main.nbl > "$tmp/mlir.nbl"
    for compiler in "$tmp/first" "$tmp/second"; do
        translate "$compiler" "$tmp/reuse.nbl"
        "$tmp/program" </dev/null > "$tmp/reuse.actual"
        diff -u tests/ir/reuse.expected "$tmp/reuse.actual"

        build_ir "$compiler" "$compiler.ir"
        python3 tools/modules.py --check "$compiler.ir" examples/scalar.nbl > "$tmp/example.ir"
        diff -u tests/ir/scalar.expected "$tmp/example.ir"
        translate "$compiler" "$tmp/mlir.nbl"
        mv "$tmp/program" "$compiler.mlir"
        python3 tests/ir/mlir.py "$compiler.ir" "$compiler.mlir" "$tmp" > "$compiler.mlir.out"
        python3 tests/ir/calls.py "$compiler.ir" "$compiler.mlir" "$tmp" >> "$compiler.mlir.out"
        python3 tests/ir/lets.py "$compiler.ir" "$compiler.mlir" "$tmp" "$compiler" >> "$compiler.mlir.out"
        python3 tests/ir/loops.py "$compiler.ir" "$compiler.mlir" "$tmp" "$compiler" >> "$compiler.mlir.out"
        python3 tests/ir/storage.py "$compiler.ir" "$compiler.mlir" "$tmp" "$compiler" >> "$compiler.mlir.out"
        python3 tests/ir/check.py "$compiler.ir" "$tmp" "$compiler.probe"
        translate "$compiler" "$tmp/ir-native.nbl"
        "$tmp/program" </dev/null > "$tmp/ir.actual"
        diff -u "$tmp/ir.expected" "$tmp/ir.actual"
    done
    cmp "$tmp/first.mlir.out" "$tmp/second.mlir.out"
    cmp "$tmp/first.ir.c" "$tmp/second.ir.c"
)
echo 'Both compiler generations passed scalar IR differential checks'
echo 'Both compiler generations passed frozen scalar snapshot checks'
