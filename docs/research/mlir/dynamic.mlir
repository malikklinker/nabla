// Research observations only: pilot status, sum (zero on error), loop visits.
func.func @dynamic_dot(%a: memref<?xi32>, %b: memref<?xi32>) -> (i32, i128, i32) {
  %start = arith.constant 0 : index
  %step = arith.constant 1 : index
  %limit = arith.constant 16 : index
  %n = memref.dim %a, %start : memref<?xi32>
  %m = memref.dim %b, %start : memref<?xi32>
  %left_ok = arith.cmpi ule, %n, %limit : index
  %right_ok = arith.cmpi ule, %m, %limit : index
  %bounded = arith.andi %left_ok, %right_ok : i1
  %equal = arith.cmpi eq, %n, %m : index
  %valid = arith.andi %bounded, %equal : i1

  %zero32 = arith.constant 0 : i32
  %invalid = arith.constant 2 : i32
  %mismatch = arith.constant 3 : i32
  %shape = arith.select %equal, %zero32, %mismatch : i32
  %status = arith.select %bounded, %shape, %invalid : i32

  // Guard the work itself. Both errors give the loop an empty range.
  %end = arith.select %valid, %n, %start : index
  %zero = arith.constant 0 : i128
  %one = arith.constant 1 : i32
  %sum, %visits = scf.for %i = %start to %end step %step
      iter_args(%acc = %zero, %count = %zero32) -> (i128, i32) {
    %x = memref.load %a[%i] : memref<?xi32>
    %y = memref.load %b[%i] : memref<?xi32>
    %wide_x = arith.extsi %x : i32 to i128
    %wide_y = arith.extsi %y : i32 to i128
    %product = arith.muli %wide_x, %wide_y : i128
    %next = arith.addi %acc, %product : i128
    %visited = arith.addi %count, %one : i32
    scf.yield %next, %visited : i128, i32
  }
  return %status, %sum, %visits : i32, i128, i32
}
