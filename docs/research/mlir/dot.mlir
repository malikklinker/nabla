// Arithmetic only, after the pilot has validated both inputs and their lengths.
func.func @dot(%a: memref<2xi32>, %b: memref<2xi32>) -> i128 {
  %start = arith.constant 0 : index
  %step = arith.constant 1 : index
  %n = memref.dim %a, %start : memref<2xi32>
  %zero = arith.constant 0 : i128
  %sum = scf.for %i = %start to %n step %step iter_args(%acc = %zero) -> i128 {
    %x = memref.load %a[%i] : memref<2xi32>
    %y = memref.load %b[%i] : memref<2xi32>
    %wide_x = arith.extsi %x : i32 to i128
    %wide_y = arith.extsi %y : i32 to i128
    %product = arith.muli %wide_x, %wide_y : i128
    %next = arith.addi %acc, %product : i128
    scf.yield %next : i128
  }
  return %sum : i128
}
