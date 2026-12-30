// Reference edges in declaration order. Immutable aliases keep their
// original operand even if the corresponding mutable slot is rebound.
func.func @nabla_update(%x: i64, %y: i64, %flag: i64) -> i64 {
  %zero = arith.constant 0 : i64
  %test = arith.cmpi ne, %flag, %zero : i64
  cf.cond_br %test, ^sequential, ^equal
^sequential:
  %a = arith.subi %x, %y : i64
  %b = arith.subi %y, %a : i64
  cf.br ^end(%x, %y, %flag, %a, %b : i64, i64, i64, i64, i64)
^equal:
  %left = arith.subi %x, %y : i64
  %right = arith.subi %x, %y : i64
  cf.br ^end(%x, %y, %flag, %left, %right : i64, i64, i64, i64, i64)
^end(%xx: i64, %yy: i64, %ff: i64, %first: i64, %second: i64):
  %delta = arith.subi %first, %second : i64
  %answer = arith.addi %delta, %x : i64
  func.return %answer : i64
}

func.func @nabla_nested(%x: i64, %y: i64, %flag: i64) -> i64 {
  %zero = arith.constant 0 : i64
  %test = arith.cmpi ne, %flag, %zero : i64
  cf.cond_br %test, ^outer, ^other
^outer:
  %test_x = arith.cmpi ne, %x, %zero : i64
  cf.cond_br %test_x, ^subtract, ^copy
^subtract:
  %diff = arith.subi %y, %x : i64
  cf.br ^inner(%x, %y, %flag, %x, %diff : i64, i64, i64, i64, i64)
^copy:
  cf.br ^inner(%x, %y, %flag, %y, %y : i64, i64, i64, i64, i64)
^inner(%ix: i64, %iy: i64, %iflag: i64, %iput: i64, %side: i64):
  %sum = arith.addi %iput, %side : i64
  cf.br ^merge(%ix, %iy, %iflag, %sum : i64, i64, i64, i64)
^other:
  %early = arith.cmpi ne, %y, %zero : i64
  cf.cond_br %early, ^exit, ^empty
^exit:
  %result = arith.subi %x, %y : i64
  func.return %result : i64
^empty:
  cf.br ^continue(%x, %y, %flag, %x : i64, i64, i64, i64)
^continue(%cx: i64, %cy: i64, %cf: i64, %cp: i64):
  %one = arith.constant 1 : i64
  %new_x = arith.addi %x, %one : i64
  %new_put = arith.subi %new_x, %cy : i64
  cf.br ^merge(%new_x, %cy, %cf, %new_put : i64, i64, i64, i64)
^merge(%mx: i64, %my: i64, %mf: i64, %mp: i64):
  %test_y = arith.cmpi ne, %my, %zero : i64
  cf.cond_br %test_y, ^add, ^skip
^add:
  %updated = arith.addi %mx, %mp : i64
  cf.br ^end(%updated, %my, %mf, %mp : i64, i64, i64, i64)
^skip:
  cf.br ^end(%mx, %my, %mf, %mp : i64, i64, i64, i64)
^end(%out_x: i64, %out_y: i64, %out_f: i64, %out_put: i64):
  %two = arith.constant 2 : i64
  %twice = arith.muli %out_put, %two : i64
  %answer = arith.subi %out_x, %twice : i64
  func.return %answer : i64
}
