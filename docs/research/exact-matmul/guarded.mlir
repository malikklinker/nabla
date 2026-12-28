// Fixture-only statuses. Both dynamic K lengths must satisfy the dot bound,
// even if the output is empty. Assume valid buffers, stable inputs, private C.
func.func @guarded(%a: memref<?x?xi32>, %b: memref<?x?xi32>,
                   %c: memref<?x?xi128>, %tiled: i1) -> i32 {
  %zero = arith.constant 0 : index
  %one = arith.constant 1 : index
  %limit = arith.constant 16 : index
  %m = memref.dim %a, %zero : memref<?x?xi32>
  %ka = memref.dim %a, %one : memref<?x?xi32>
  %kb = memref.dim %b, %zero : memref<?x?xi32>
  %n = memref.dim %b, %one : memref<?x?xi32>
  %rows = memref.dim %c, %zero : memref<?x?xi128>
  %cols = memref.dim %c, %one : memref<?x?xi128>

  %left = arith.cmpi ule, %ka, %limit : index
  %right = arith.cmpi ule, %kb, %limit : index
  %bounded = arith.andi %left, %right : i1
  %inner = arith.cmpi eq, %ka, %kb : index
  %height = arith.cmpi eq, %m, %rows : index
  %width = arith.cmpi eq, %n, %cols : index
  %out = arith.andi %height, %width : i1
  %compatible = arith.andi %inner, %out : i1
  %valid = arith.andi %bounded, %compatible : i1

  scf.if %valid {
    scf.if %tiled {
      func.call @named(%a, %b, %c) : (memref<?x?xi32>, memref<?x?xi32>, memref<?x?xi128>) -> ()
    } else {
      func.call @serial(%a, %b, %c) : (memref<?x?xi32>, memref<?x?xi32>, memref<?x?xi128>) -> ()
    }
  }
  %ok = arith.constant 0 : i32
  %invalid = arith.constant 2 : i32
  %mismatch = arith.constant 3 : i32
  %shape = arith.select %compatible, %ok, %mismatch : i32
  %status = arith.select %bounded, %shape, %invalid : i32
  return %status : i32
}
