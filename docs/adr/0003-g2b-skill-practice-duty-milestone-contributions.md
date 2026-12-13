# 3. G2b: skill / practice / duty milestone contributions

- Date: 2026-12-13
- Deciders: data owner (Morgan), ontology build
- Implements: [ADR-0001](0001-g2-weight-semantics-computed-centrality.md) (the weight semantics)
  and [ADR-0002](0002-milestone-contribution-weight-carrier.md) (the reified-node carrier), whose
  "More information" names this increment: "Follow-on increments (G2b): `contributionFromSkill` /
  `...Practice` / `...Duty`, same node shape."

## Status

**accepted** (2026-12-13). Extends the milestone-contribution weights from activities (G2a, 0.31.0)
to skills, practices, and duties, on the same `spf:MilestoneContribution` node shape.

## Context and problem statement

ADR-0001 pinned the weight measure for every Q4 entity kind, and ADR-0002 pinned the carrier and
shipped it for activities (G2a). This increment (G2b) builds the deferred second clause of Q4 — "the
practices / duties / skills needed to succeed at a milestone." Nothing about the *semantics* or the
*carrier* is reopened; both are already accepted. What this ADR records is the small set of concrete
build choices G2b makes, so a future reader does not have to reverse-engineer them from the generator.

## Decision drivers

- **Faithful to ADR-0001's measure.** `weight(E, M)` = the count of distinct deliverables of `M` whose
  owned dependency set includes `E`, computed as a pure function of already-owned edges (no new source
  column, no drift surface).
- **No rework of the G2a carrier.** ADR-0002 requires the new kinds to be sibling `contributionFrom*`
  properties on the same node shape; the activity nodes shipped in 0.31.0 must not be disturbed.
- **Cross-kind IRI uniqueness.** Contribution IRIs must not collide when an activity, a skill, a
  practice, and a duty can each contribute to the same milestone.

## Considered Options

### The composing edges (per kind)

Chosen, straight from ADR-0001's definition and the schema's existing derivation chains (all composed
from **stored, owned** edges — the generator recomputes, it does not rely on a reasoner):

- **Skill** — `weight(S, M)` = count of distinct deliverables `D` such that `D deliverableMarksMilestone
  M` and some activity `A` has `D deliverableRequiresActivity A` and `A activityRequiresSkill S`. This is
  the stored realisation of the derived `spf:deliverableRequiresSkill` chain
  (`deliverableRequiresActivity ∘ activityRequiresSkill`).
- **Practice** — same, through `A activityInvolvesPractice P` (the derived `deliverableInvolvesPractice`
  chain, `deliverableRequiresActivity ∘ activityInvolvesPractice`).
- **Duty** — `weight(Dt, M)` = count of distinct deliverables `D` such that `D deliverableMarksMilestone
  M` and `Dt dutyResponsibleForDeliverable D` (duty ownership of the deliverable, owned in `duties.ttl`).

A deliverable that reaches a skill or practice through several of its activities still counts **once**
(the measure is distinct deliverables, per ADR-0001), so the generator unions each deliverable's
dependency set per kind before counting.

### Scope — skill / practice / duty only, not stakeholder

ADR-0001's dependency-set definition also mentions stakeholders (`deliverableServesStakeholder`), but
Q4's second clause asks only for "practices / duties / skills needed to succeed," and ADR-0002 named
exactly those three as the G2b siblings. **Stakeholder contributions are therefore out of scope here.**
If a stakeholder weight is later wanted it is a cheap, additive increment on the same node shape (a
`contributionFromStakeholder` sibling), not a change to this one.

### IRI scheme — tag the new kinds, keep activity IRIs unchanged

- **Chosen:** new kinds carry a kind tag — `contribution-skill-{s}-for-{m}`,
  `contribution-practice-{p}-for-{m}`, `contribution-duty-{d}-for-{m}` — while **activity contributions
  keep their 0.31.0 IRIs** (`contribution-{a}-for-{m}`, untagged). This honours ADR-0002's "no rework of
  the carrier": the 146 activity nodes shipped in 0.31.0 are byte-for-byte unchanged. The new tags make
  skill/practice/duty IRIs structurally distinct from each other, and the generator's existing
  collision guard (retained and extended across all kinds) fails closed on any residual clash.
- **Rejected — re-key every kind uniformly** (`contribution-activity-{a}-for-{m}`, …). Cleaner in
  isolation, but it rewrites the 146 activity IRIs that 0.31.0 already published, which is the "rework"
  ADR-0002 set out to avoid, for no functional gain (the collision guard already covers uniqueness).

## Decision outcome

Extend `tools/build_milestone_contributions.py` (not a new generator) to compute all four kinds through
one kind-table, reading the built sibling A-Box files (`deliverables.ttl`, `activities.ttl`,
`milestones.ttl`, `skills.ttl`, `practices.ttl`, `duties.ttl`). Add `spf:contributionFromSkill`,
`spf:contributionFromPractice`, `spf:contributionFromDuty` (each an `owl:FunctionalProperty`, domain
`spf:MilestoneContribution`, range the kind's class). Emit one section per kind; the activity section is
unchanged. The `spf:milestone-all-milestones` aggregate stays excluded for every kind.

### Consequences

Good:

- Q4's second clause ("skills / practices / duties needed at milestone M") becomes a ranked lookup, with
  zero new source data — the same derive-don't-store guarantee as G2a.
- The carrier and the activity nodes are untouched; G2b is purely additive.
- All four kinds share one recompute-and-diff gate, so none can drift.

Bad / accepted costs:

- **More reified nodes** (read-amplification), mitigated by the same per-milestone projection the serving
  layer will build (ADR-0002, design P5).
- **IRI asymmetry** — activity contributions are untagged, the three new kinds are tagged. Accepted
  deliberately to avoid re-keying published 0.31.0 IRIs; the asymmetry is recorded here so it is not a
  surprise.
- **Definition coupling** — the skill and practice weights depend on the activity composing edges staying
  in step with the derivation chains they realise; the recompute-and-diff gate enforces this by
  rebuilding from the edges every run.

### Confirmation

Held to the code by: the recompute-and-diff gate (the test suite rebuilds the file and diffs, so an
altered weight fails closed), the generator's fail-closed killing tests (per kind: a drained composing
edge, a dangling target, an empty target A-Box, a kind that computes zero contributions, and an IRI
collision), and a control weight asserted against a hand-worked count for each kind.
The activity nodes' invariance is proven by comparing the `contributionFromActivity` weight set before
and after against the 0.31.0 file.

## More information

- Implements [ADR-0001](0001-g2-weight-semantics-computed-centrality.md) and
  [ADR-0002](0002-milestone-contribution-weight-carrier.md).
- Design context: `docs/design/deep-reasoning-serving-layer.md` §3 (G2), §5 (P5), §6 (A1).
