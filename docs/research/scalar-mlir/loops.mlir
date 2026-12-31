// Independent reference for walk. The false edge sees the last tested
// pair, even on the first visit. The immutable saved value remains %x.
func.func @nabla_walk(%x: i64, %y: i64, %n: i64) -> i64 {
  %zero = arith.constant 0 : i64
  %sum = arith.addi %x, %y : i64
  cf.br ^header(%sum, %y, %n : i64, i64, i64)
^header(%a: i64, %b: i64, %i: i64):
  %limit = arith.constant 0 : i64
  %positive = arith.cmpi sgt, %i, %limit : i64
  %value = arith.extui %positive : i1 to i64
  %test = arith.cmpi ne, %value, %zero : i64
  cf.cond_br %test, ^step, ^done
^step:
  %next_a = arith.addi %a, %i : i64
  %term = arith.muli %next_a, %i : i64
  %next_b = arith.addi %b, %term : i64
  %one = arith.constant 1 : i64
  %next_i = arith.subi %i, %one : i64
  cf.br ^header(%next_a, %next_b, %next_i : i64, i64, i64)
^done:
  %delta = arith.subi %a, %b : i64
  %answer = arith.addi %delta, %x : i64
  func.return %answer : i64
}
