module {
  // bootstrap/runtime.h writes one byte and returns zero on success.
  func.func private @n_put(i64) -> i64

  func.func @both(%x: i64) -> i64 {
    %zero = arith.constant 0 : i64
    %p = arith.cmpi ne, %x, %zero : i64
    cf.cond_br %p, ^rhs, ^done(%p : i1)
  ^rhs:
    %a = arith.constant 65 : i64
    %r = func.call @n_put(%a) : (i64) -> i64
    %q = arith.cmpi ne, %r, %zero : i64
    cf.br ^done(%q : i1)
  ^done(%v: i1):
    %result = arith.extui %v : i1 to i64
    func.return %result : i64
  }

  func.func @either(%x: i64) -> i64 {
    %zero = arith.constant 0 : i64
    %p = arith.cmpi ne, %x, %zero : i64
    cf.cond_br %p, ^done(%p : i1), ^rhs
  ^rhs:
    %b = arith.constant 66 : i64
    %r = func.call @n_put(%b) : (i64) -> i64
    %q = arith.cmpi ne, %r, %zero : i64
    cf.br ^done(%q : i1)
  ^done(%v: i1):
    %result = arith.extui %v : i1 to i64
    func.return %result : i64
  }

  func.func @sequence(%x: i64) -> i64 {
    %left = func.call @both(%x) : (i64) -> i64
    %result = func.call @either(%left) : (i64) -> i64
    func.return %result : i64
  }

  // Deliberately wrong for x == 0. The call has already written A.
  func.func @eager(%x: i64) -> i64 {
    %zero = arith.constant 0 : i64
    %p = arith.cmpi ne, %x, %zero : i64
    %a = arith.constant 65 : i64
    %r = func.call @n_put(%a) : (i64) -> i64
    %q = arith.cmpi ne, %r, %zero : i64
    %and = arith.andi %p, %q : i1
    %result = arith.extui %and : i1 to i64
    func.return %result : i64
  }
}
