// Independent positional reference for tests/ir/returns.nbl.
// Keep the scalar printer's zero helper and i64 boolean convention.
func.func @nabla_route(%f: i64, %a: i64, %b: i64) -> i64 {
  %z = arith.constant 0 : i64
  %nonzero = arith.cmpi ne, %f, %z : i64
  cf.cond_br %nonzero, ^first, ^second
^first:
  func.return %a : i64
^second:
  func.return %b : i64
}

func.func @nabla_distance(%a: i64, %b: i64) -> i64 {
  %z = arith.constant 0 : i64
  %lt = arith.cmpi slt, %a, %b : i64
  %flag = arith.extui %lt : i1 to i64
  %take = arith.cmpi ne, %flag, %z : i64
  cf.cond_br %take, ^ascending, ^descending
^ascending:
  %up = arith.subi %b, %a : i64
  func.return %up : i64
^descending:
  %down = arith.subi %a, %b : i64
  func.return %down : i64
}

func.func @nabla_mixed(%a: i64, %b: i64) -> i64 {
  %z = arith.constant 0 : i64
  %sum = arith.addi %a, %b : i64
  %literal = arith.constant 0 : i64
  %negative = arith.cmpi slt, %sum, %literal : i64
  %x = arith.extui %negative : i1 to i64
  %empty = arith.cmpi eq, %b, %z : i64
  %y = arith.extui %empty : i1 to i64
  %p = arith.cmpi ne, %x, %z : i64
  %q = arith.cmpi ne, %y, %z : i64
  %either = arith.ori %p, %q : i1
  %flag = arith.extui %either : i1 to i64
  %test = arith.cmpi ne, %flag, %z : i64
  cf.cond_br %test, ^product, ^offset
^product:
  %difference = arith.subi %b, %a : i64
  %result = arith.muli %difference, %b : i64
  func.return %result : i64
^offset:
  %minimum = arith.constant -9223372036854775808 : i64
  %l = arith.cmpi ne, %a, %z : i64
  %r = arith.cmpi ne, %b, %z : i64
  %both = arith.andi %l, %r : i1
  %increment = arith.extui %both : i1 to i64
  %other = arith.addi %minimum, %increment : i64
  func.return %other : i64
}

func.func @nabla_folded() -> i64 {
  %z = arith.constant 0 : i64
  %minimum = arith.constant -9223372036854775808 : i64
  %test = arith.cmpi ne, %minimum, %z : i64
  cf.cond_br %test, ^taken, ^skipped
^taken:
  %seven = arith.constant 7 : i64
  func.return %seven : i64
^skipped:
  %nine = arith.constant 9 : i64
  func.return %nine : i64
}
