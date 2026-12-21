-- Lean 4.19.0, no external libraries.
universe u

structure ChainFragment (A : Type u) where
  zero : A
  upper : A → A
  lower : A → A
  square : ∀ x, lower (upper x) = zero

theorem imageInKernel {A : Type u} (c : ChainFragment A) (y : A)
    (h : ∃ x, c.upper x = y) : c.lower y = c.zero := by
  obtain ⟨x, rfl⟩ := h
  exact c.square x

#print axioms imageInKernel

def exampleChain : ChainFragment Nat where
  zero := 0
  upper := Nat.succ
  lower := fun _ => 0
  square := fun _ => rfl

example : exampleChain.lower (exampleChain.upper 4) = 0 := rfl

example (n : Nat) : n + 0 = n := rfl
example (n : Nat) : 0 + n = n := Nat.zero_add n

partial def spin (n : Nat) : Nat := spin n
-- Never evaluate spin. The logical checker cannot unfold it.
