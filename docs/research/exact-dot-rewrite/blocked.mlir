// As in ../mlir/dot.mlir, substitute only the static extent after validation.
func.func @blocked(%a: memref<2xi32>, %b: memref<2xi32>) -> i128 {
  %start = arith.constant 0 : index
  %one = arith.constant 1 : index
  %four = arith.constant 4 : index
  %n = memref.dim %a, %start : memref<2xi32>
  %zero = arith.constant 0 : i128
  %sum = scf.for %base = %start to %n step %four iter_args(%acc = %zero) -> i128 {
    %limit = arith.addi %base, %four : index
    %end = arith.minui %limit, %n : index
    %part = scf.for %i = %base to %end step %one iter_args(%local = %zero) -> i128 {
      %x = memref.load %a[%i] : memref<2xi32>
      %y = memref.load %b[%i] : memref<2xi32>
      %wide_x = arith.extsi %x : i32 to i128
      %wide_y = arith.extsi %y : i32 to i128
      %product = arith.muli %wide_x, %wide_y : i128
      %next = arith.addi %local, %product : i128
      scf.yield %next : i128
    }
    %combined = arith.addi %acc, %part : i128
    scf.yield %combined : i128
  }
  return %sum : i128
}
