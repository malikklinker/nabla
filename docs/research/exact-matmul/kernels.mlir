// The harness supplies compatible shapes and distinct, private destinations.
func.func @serial(%a: memref<?x?xi32>, %b: memref<?x?xi32>, %c: memref<?x?xi128>) {
  %start = arith.constant 0 : index
  %one = arith.constant 1 : index
  %m = memref.dim %a, %start : memref<?x?xi32>
  %n = memref.dim %b, %one : memref<?x?xi32>
  %k = memref.dim %a, %one : memref<?x?xi32>
  %zero = arith.constant 0 : i128
  scf.for %i = %start to %m step %one {
    scf.for %j = %start to %n step %one {
      %sum = scf.for %p = %start to %k step %one iter_args(%acc = %zero) -> i128 {
        %x = memref.load %a[%i, %p] : memref<?x?xi32>
        %y = memref.load %b[%p, %j] : memref<?x?xi32>
        %wide_x = arith.extsi %x : i32 to i128
        %wide_y = arith.extsi %y : i32 to i128
        %product = arith.muli %wide_x, %wide_y : i128
        %next = arith.addi %acc, %product : i128
        scf.yield %next : i128
      }
      memref.store %sum, %c[%i, %j] : memref<?x?xi128>
    }
  }
  return
}

func.func @named(%a: memref<?x?xi32>, %b: memref<?x?xi32>, %c: memref<?x?xi128>) {
  %zero = arith.constant 0 : i128
  linalg.fill ins(%zero : i128) outs(%c : memref<?x?xi128>)
  linalg.matmul {cast = #linalg.type_fn<cast_signed>}
    ins(%a, %b : memref<?x?xi32>, memref<?x?xi32>) outs(%c : memref<?x?xi128>)
  return
}
