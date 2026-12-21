-- Lean 4.19.0. A loan is a unique pair of an arena and a borrower.
-- One active loan per pair. All loans are shared reads.
namespace Nabla
inductive Arena where | a | b deriving DecidableEq
inductive Borrower where | host | task | device deriving DecidableEq
open Arena Borrower
abbrev Loan := Arena × Borrower
abbrev Live := List Loan

inductive Op where
  | acquire (l : Loan)
  | cancel (r : Arena)
  | release (l : Loan)
  | reset (r : Arena)
  deriving DecidableEq
open Op

-- release models a confirmed last use, never just a request.
def step (s : Live) : Op → Option Live
  | acquire l => if l ∈ s then none else some (l :: s)
  | cancel r => if (r, task) ∈ s then some s else none
  | release l => if l ∈ s then some (s.erase l) else none
  | reset r => if r ∈ s.map Prod.fst then none else some s

def accepts (ops : List Op) : Bool :=
  (ops.foldlM step []).map List.isEmpty |>.getD false

theorem noLiveReset (s : Live) (r : Arena) (who : Borrower)
    (live : (r, who) ∈ s) : step s (reset r) = none := by
  have h : r ∈ s.map Prod.fst := List.mem_map.mpr ⟨(r, who), live, rfl⟩
  unfold step
  exact if_pos h

#print axioms noLiveReset

-- Identical operations, different order. Each loan is released exactly once.
def good := [acquire (a,host), release (a,host), reset a]
def bad := [acquire (a,host), reset a, release (a,host)]
example : good.Perm bad := List.Perm.cons _ (List.Perm.swap _ _ _)
example : accepts good = true := by decide
example : accepts bad = false := by decide
example : accepts [acquire (a,host), reset b, release (a,host)] = true := by decide
example : accepts [acquire (a,task), cancel a, reset a, release (a,task)] = false := by decide
example : accepts [acquire (a,task), cancel a, release (a,task), reset a] = true := by decide
example : accepts [acquire (a,task), acquire (a,device), release (a,task),
                   reset a, release (a,device)] = false := by decide
example : accepts [acquire (a,device), release (a,device), reset a] = true := by decide
example : accepts [acquire (a,host), release (b,host)] = false := by decide
example : accepts [acquire (a,host), release (a,host), release (a,host)] = false := by decide
-- Negative control. Treating cancellation as completion hides the live task.
def premature (op : Op) : Op := match op with
  | cancel r => release (r,task)
  | other => other
def interrupted := [acquire (a,task), cancel a, reset a]
example : accepts interrupted = false := by decide
example : accepts (interrupted.map premature) = true := by decide
end Nabla
