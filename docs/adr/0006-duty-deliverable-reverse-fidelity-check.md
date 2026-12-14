# ADR-0006: The duty→deliverable duplicate is cross-checked as a reverse owner-superset drift gate

- Status: accepted
- Date: 2026-12-13
- Deciders: the maintainer (mdenner1234) and the ontology build agent

## Context and problem statement

`spf:dutyResponsibleForDeliverable` is an owned, stored link built from `duties.csv` →
"Responsible Deliverables" (133 edges over 18 duties). ADR-0004's source-of-truth registry
recorded a known duplicate of this fact — `deliverables.csv` → "Duty Who Owns the
Deliverable", a deliverable-side column naming each deliverable's owning duty — and marked
it `check: "documented"`: a declared duplicate whose build-time cross-check was **not yet
implemented**. The registry's note said the two disagree "~15%" and that the duty side is
sole owner.

`documented` is an honest placeholder, not protection. The keystone's disjointness rule
(repo files only) already stops that column from being registered as a *second* owner, but
nothing measured whether the disagreement was still ~15% or had grown, and nothing would
fail if a future edit to the deliverable-side column introduced a new conflicting edge. The
registry promised a cross-check it did not have.

Two facts about the duplicate's shape had to be settled before a check could be written:

1. **Direction.** The owner (`duties.csv` "Responsible Deliverables") is a duty-keyed list
   of deliverables. The duplicate (`deliverables.csv` "Duty Who Owns the Deliverable") is the
   *reverse*: a per-row pointer, each deliverable naming its owning duty. This is unlike the
   only other cross-checked drift so far (the former role→activity `owner-superset`, now
   retired in 0.36.0), whose duplicate was a *generic column repeated identically across every
   row*. The existing `check_owner_superset` cannot read a reverse per-row pointer.
2. **The real drift.** Measured against the current CSVs (names resolve cleanly, 0 dangling):
   the owner asserts 133 edges, the duplicate 126; they share 119. The duplicate asserts **7**
   edges the owner lacks, and the owner asserts **14** the duplicate lacks. 21 of 140 union
   edges disagree — the documented ~15%.

## Decision drivers

- The registry must not carry a `documented` gap that could instead be enforced.
- The duty side is the sole owner (ADR-0005's RACI reasoning and the single-source rule,
  [[spf-ontology-single-source]]); the check must treat it as authoritative, not force a
  symmetric reconciliation the data does not support.
- Drift must be **frozen**: the known disagreement is tolerated, but a *new* conflicting edge
  must fail the build, and a reconciled edge must be reported so the allowlist shrinks.
- The mechanism must reuse the existing drift-gate vocabulary and allowlist discipline
  (ADR-0004), not invent a parallel one.

## Considered options

1. **Leave it `documented`.** Keep the placeholder; defer the cross-check again. Zero new
   protection; the registry keeps promising a check it does not have.
2. **A reverse owner-superset drift gate** (this decision): add an `owner-superset-reverse`
   check that normalizes both the owner list column and the reverse per-row pointer to
   `(duty, deliverable)` edges, requires the owner to be a superset of the duplicate except an
   explicit 7-edge allowlist, treats owner-only edges as acceptable, and fails on any new
   drift or any pointer naming a non-existent duty.
3. **`must-agree`.** Require the two columns to be identical. Rejected: they genuinely
   disagree on 21 edges; the deliverable-side column is an incomplete, partly-conflicting hand
   copy, and the duty side is sole owner. Forcing equality would either fail permanently or
   demand that the ontology repo drive a 21-edge source reconciliation it does not own.
4. **Fix the source only.** Reconcile the two columns in Baserow and change nothing in the
   repo. The right upstream fix (and recorded as follow-up), but it protects the repo today
   no more than option 1, and cannot stop a future conflicting edit from being silently
   absorbed.

## Decision outcome

Chosen: **option 2**, the reverse owner-superset drift gate.

- A new `check: "owner-superset-reverse"` in `ontology/source-of-truth.json` on the
  `duty-responsible-for-deliverable` fact, carrying `owner_key_column` ("Duty Name"),
  `dup_subject_column` ("Deliverable Name"), `dup_pointer_column` ("Duty Who Owns the
  Deliverable"), and the explicit 7-edge `allowlist` (one Project Management edge, six UX
  Design edges).
- `tools/check_source_fidelity.py` gains `check_owner_superset_reverse`: it builds owner edges
  `(duty, deliverable)` from the owner list column and duplicate edges `(duty, deliverable)`
  from the reverse pointer, fails on any `dup − owner` edge not in the allowlist, fails if a
  pointer names a duty that is not a value of the owner key column (referential integrity),
  reports any allowlist edge that now agrees (reconciled upstream → shrink the allowlist), and
  reports the count of owner-only edges as acceptable (the owner is authoritative and may hold
  more than the incomplete copy).
- The registry's `documented`-duplicate count drops to 0; this was the last placeholder.

The asymmetry is deliberate: owner-superset, not equality. The 14 owner-only edges are the
owner legitimately holding more than an incomplete copy and are not drift. Only the 7
duplicate-only edges are a risk — they are what a future "second owner" mistake would
materialize — so they are the ones frozen under the allowlist.

### Consequences

Good:

- The registry no longer carries a `documented` gap; every declared duplicate now has an
  implemented cross-check or is enforced by its owning generator's mirror gate.
- The duty→deliverable disagreement is frozen at its measured 7 edges; a new conflicting
  deliverable-side edit is a loud build failure, and a reconciled edge is reported so the
  allowlist only shrinks.
- The drift-gate vocabulary generalizes to reverse per-row duplicates, the common
  "child names its parent" CSV shape, so the next such duplicate reuses the mechanism.

Costs and honest limits:

- `check_source_fidelity.py` needs the framework CSVs, so this check runs where the
  generators run, **not in CI** (unchanged from ADR-0004). CI still enforces only the
  repo-only keystone (one owner per fact, owner/duplicate columns disjoint). The committed
  discrimination lives in `tests/test_gates.py` against synthetic fixtures, which run in CI.
- The gate freezes the drift; it does not resolve it. The deepest fix is upstream: reconcile
  the two Baserow columns (or make "Duty Who Owns the Deliverable" a rollup of the duty-side
  link, as "Required Activities" already is per ADR-0005), then shrink the allowlist to 0.
- The check proves the duplicate is a subset of the owner within the allowlist; it does not
  prove the *owner itself* is correct against the real world — that is the maintainer's
  authority, not a machine's.

### Confirmation

Held to the code by `tools/check_source_fidelity.py` run against the framework CSVs
(observed: exit 0 with the 7-edge allowlist, the 14 owner-only edges reported, `documented`
count 0; dropping any one allowlist edge produces a NEW-drift failure), and by discriminating
tests in `tests/test_gates.py` section 17 against synthetic fixtures: a reverse pointer within
the owner passes; an owner that holds edges the duplicate omits passes and is reported (the
owner-superset asymmetry, discriminated so a future drift to `must-agree` fails CI); a new
un-allowlisted reverse edge fails; an allowlisted edge passes; a pointer to a non-existent
owner fails; a missing owner key column and a missing duplicate pointer column each fail
closed. FLOOR raised 455 → 462.

## More information

- Implements the cross-check ADR-0004 deferred for this duplicate (its `check` was
  `documented`). Generalizes the retired role→activity `owner-superset` gate (0.25.0–0.35.0)
  to a reverse per-row pointer.
- The duty side's ownership rests on the same RACI reasoning as ADR-0005.
- Follow-up (upstream): reconcile `deliverables.csv` "Duty Who Owns the Deliverable" against
  `duties.csv` "Responsible Deliverables" in Baserow, then shrink the allowlist toward 0.
