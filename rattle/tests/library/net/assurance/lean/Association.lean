-- SPDX-License-Identifier: Apache-2.0
/-!
One SCTP endpoint, RFC 9260 §4. Each input is a *validated* event and a flag
for DATA still outstanding after processing any cumulative acknowledgement.
The sender, timers, packet checks and cookie authentication are outside this
model. The only interface to the Rattle implementation is the numeric table
at the end of the file.
-/

inductive State where
  | closed | waiting | echoed | established
  | pending | sent | received | ackSent
  deriving BEq

inductive Event where
  | other | request | init | initAck | validEcho | cookieAck
  | close | drained | shutdown | shutdownAck | complete | abort | timeout | giveUp

open State Event

def step (s : State) (e : Event) (busy : Bool) : State :=
  match e with
  -- Exceptional termination (§§8.1, 9.1).
  | .abort | .giveUp => closed
  -- Active open, passive open and collisions (§§5.1, 5.2.4).
  | .request => if s == closed then waiting else s
  | .initAck => if s == waiting then echoed else s
  | .cookieAck => if s == echoed then established else s
  | .validEcho =>
    match s with
    | .closed | .waiting | .echoed => established
    | .established | .pending | .sent | .received | .ackSent => s
  -- Graceful shutdown, including simultaneous requests (§9.2).
  | .close => if s == established then (if busy then pending else sent) else s
  | .shutdown =>
    match s with
    | .established | .pending | .sent | .received => if busy then received else ackSent
    | .closed | .waiting | .echoed | .ackSent => s
  | .drained =>
    if busy then s
    else if s == pending then sent
    else if s == received then ackSent
    else s
  | .shutdownAck => if !busy && (s == sent || s == ackSent) then closed else s
  | .complete => if !busy && s == ackSent then closed else s
  | .init | .timeout | .other => s

-- §5.2.5. A correctly tagged COOKIE ACK can still arrive too early.
theorem earlyAck (busy : Bool) : step waiting cookieAck busy = waiting := rfl

-- §§5.1, 9.2. A timeout alone does not decide to give up.
theorem retry (s : State) (busy : Bool) : step s .timeout busy = s := rfl

-- §9.2. With outstanding DATA, only exceptional events can close a live association.
theorem drainBeforeClose (s : State) (e : Event)
    (live : s ≠ closed) (done : step s e true = closed) : e = .abort ∨ e = .giveUp := by
  cases s <;> cases e <;> first | contradiction | exact .inl rfl | exact .inr rfl

-- Histories are stored newest first. List.Sublist preserves order and permits
-- intervening events. It does not require consecutive messages.
def handshake (xs : List Event) : Prop :=
  [validEcho].Sublist xs ∨ [cookieAck, initAck, request].Sublist xs

def evidence : State → List Event → Prop
  | .closed, _ => True
  | .waiting, xs => [request].Sublist xs
  | .echoed, xs => [initAck, request].Sublist xs
  | .established, xs | .pending, xs | .sent, xs | .received, xs | .ackSent, xs => handshake xs

-- After each possible transition, either no evidence is needed (CLOSED),
-- a witness starts or grows (cons_cons), or the old witness is retained
-- across an intervening event (cons). Or.inl and Or.inr select passive
-- and active handshakes respectively.
theorem preserve (s : State) (e : Event) (busy : Bool) (xs : List Event)
    (prior : evidence s xs) : evidence (step s e busy) (e :: xs) := by
  cases s <;> cases e <;> cases busy
  all_goals first
    | exact True.intro
    | exact List.Sublist.cons_cons _ (List.nil_sublist _)
    | exact List.Sublist.cons_cons _ prior
    | exact List.Sublist.cons _ prior
    | exact Or.inl (List.Sublist.cons_cons _ (List.nil_sublist _))
    | exact Or.inr (List.Sublist.cons_cons _ prior)
    | exact Or.imp (List.Sublist.cons _) (List.Sublist.cons _) prior

def replay (xs : List (Event × Bool)) : State :=
  xs.foldr (fun x prior => step prior x.1 x.2) closed

-- §§4–5. This inductive claim holds for every finite event history from CLOSED.
theorem invariant (xs : List (Event × Bool)) : evidence (replay xs) (xs.map Prod.fst) := by
  induction xs with
  | nil => exact True.intro
  | cons x past ih => exact preserve (replay past) x.1 x.2 _ ih

theorem establishedRequiresHandshake (xs : List (Event × Bool)) (up : replay xs = established) :
    handshake (xs.map Prod.fst) := by
  have proof := invariant xs
  rw [up] at proof
  exact proof

-- §5.1. Both ways of reaching ESTABLISHED really exist. These examples
-- prevent a vacuous invariant from passing by rejecting every handshake.
theorem activeOpen :
    replay [(cookieAck, false), (initAck, false), (request, false)] = established := rfl

theorem passiveOpen : replay [(validEcho, false)] = established := rfl

-- Make an unexpected axiom dependency (including a proof placeholder) a
-- build error. Lean checks dependencies transitively through helper lemmas.
/-- info: 'earlyAck' does not depend on any axioms -/
#guard_msgs in
#print axioms earlyAck
/-- info: 'retry' does not depend on any axioms -/
#guard_msgs in
#print axioms retry
/-- info: 'drainBeforeClose' does not depend on any axioms -/
#guard_msgs in
#print axioms drainBeforeClose
/-- info: 'invariant' does not depend on any axioms -/
#guard_msgs in
#print axioms invariant
/-- info: 'establishedRequiresHandshake' does not depend on any axioms -/
#guard_msgs in
#print axioms establishedRequiresHandshake
/-- info: 'activeOpen' does not depend on any axioms -/
#guard_msgs in
#print axioms activeOpen
/-- info: 'passiveOpen' does not depend on any axioms -/
#guard_msgs in
#print axioms passiveOpen

-- Internal codes shared with sctp_association::transition, not wire chunk
-- types. All unassigned event codes map to a single ignored event.
def stateCode : State → Nat
  | .closed => 0
  | .waiting => 1
  | .echoed => 2
  | .established => 3
  | .pending => 4
  | .sent => 5
  | .received => 6
  | .ackSent => 7

def eventOfCode : Nat → Event
  | 1 => .request
  | 2 => .init
  | 3 => .initAck
  | 4 => .validEcho
  | 5 => .cookieAck
  | 6 => .close
  | 7 => .drained
  | 8 => .shutdown
  | 9 => .shutdownAck
  | 10 => .complete
  | 11 => .abort
  | 12 => .timeout
  | 13 => .giveUp
  | _ => .other

def main : IO Unit := do
  for s in [closed, waiting, echoed, established, pending, sent, received, ackSent] do
    for code in [:256] do
      for busy in [false, true] do
        let next := step s (eventOfCode code) busy
        IO.println s!"{stateCode s} {code} {busy.toNat} {stateCode next}"
