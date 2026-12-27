// Test-only output to the CPU runner's stdout. Endpoints fit in one byte.
// Emit all 16 bytes of the accumulator, least significant first.
func.func private @putchar(i32) -> i32
func.func @record(%end: index, %value: i128) {
  %tag = arith.index_castui %end : index to i32
  %written = func.call @putchar(%tag) : (i32) -> i32
  %start = arith.constant 0 : index
  %width = arith.constant 128 : index
  %byte = arith.constant 8 : index
  scf.for %offset = %start to %width step %byte {
    %shift = arith.index_castui %offset : index to i128
    %bits = arith.shrui %value, %shift : i128
    %low = arith.trunci %bits : i128 to i8
    %ch = arith.extui %low : i8 to i32
    %sent = func.call @putchar(%ch) : (i32) -> i32
  }
  return
}
