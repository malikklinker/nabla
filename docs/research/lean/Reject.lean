-- Negative controls for Lean 4.19.0. The unsafe declaration alone is allowed.
example (n : Nat) : 0 + n = n := rfl

partial def bogus (n : Nat) : False := bogus n

def diverge (n : Nat) : False := diverge n

unsafe def fake : False := unsafeCast ()

theorem leak : False := fake

partial def partialZero (n : Nat) : Nat := if n == 0 then 0 else partialZero n
example : partialZero 0 = 0 := rfl
