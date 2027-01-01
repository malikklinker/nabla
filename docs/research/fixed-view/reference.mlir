// Independent positional model for kernel.nbl before any optimization.
func.func @kernel(%arena: memref<?xi8>, %size: i64, %from: i64, %len: i64, %a: i64, %b: i64) -> (i64, i64) {
  %zero = arith.constant 0 : i64
  %one = arith.constant 1 : i64
  %stride = arith.constant 8 : i64
  %max = arith.constant 1152921504606846975 : i64
  %small = arith.cmpi ule, %size, %max : i64
  cf.cond_br %small, ^check, ^layout
^check:
  %request = arith.muli %size, %stride : i64
  %base = arith.constant 0 : index
  %cap = memref.dim %arena, %base : memref<?xi8>
  %available = arith.index_cast %cap : index to i64
  %fits = arith.cmpi ule, %request, %available : i64
  cf.cond_br %fits, ^success, ^full
^success:
  %n = arith.index_cast %size : i64 to index
  %words = memref.view %arena[%base][%n] : memref<?xi8> to memref<?xi64>
  cf.br ^validate(%from, %len : i64, i64)
^validate(%start: i64, %count: i64):
  %in = arith.cmpi ule, %start, %size : i64
  cf.cond_br %in, ^length, ^bounds
^length:
  %space = arith.subi %size, %start : i64
  %enough = arith.cmpi ule, %count, %space : i64
  cf.cond_br %enough, ^compute, ^bounds
^compute:
  %x = arith.index_cast %start : i64 to index
  %k = arith.index_cast %count : i64 to index
  %window = memref.subview %words[%x] [%k] [1] : memref<?xi64> to memref<?xi64, strided<[1], offset: ?>>
  %unit = arith.constant 1 : index
  scf.for %pos = %base to %n step %unit {
    %i = arith.index_cast %pos : index to i64
    %increment = arith.muli %b, %i : i64
    %element = arith.addi %a, %increment : i64
    memref.store %element, %words[%pos] : memref<?xi64>
  }
  %initial = arith.constant 0 : i64
  cf.br ^loop(%zero, %initial : i64, i64)
^loop(%j: i64, %sum: i64):
  %continue = arith.cmpi slt, %j, %count : i64
  cf.cond_br %continue, ^guard, ^exit
^guard:
  %valid = arith.cmpi ult, %j, %count : i64
  cf.cond_br %valid, ^body, ^bounds
^body:
  %index = arith.index_cast %j : i64 to index
  %value = memref.load %window[%index] : memref<?xi64, strided<[1], offset: ?>>
  %square = arith.muli %value, %value : i64
  %total = arith.addi %sum, %square : i64
  %next = arith.addi %j, %one : i64
  cf.br ^loop(%next, %total : i64, i64)
^exit:
  return %zero, %sum : i64, i64
^layout:
  return %one, %zero : i64, i64
^full:
  %two = arith.constant 2 : i64
  return %two, %zero : i64, i64
^bounds:
  %three = arith.constant 3 : i64
  return %three, %zero : i64, i64
}
