# 2. Milestone-contribution weight carrier = reified node

- Date: 2026-12-11
- Deciders: data owner (Morgan), ontology build
- Refines: [ADR-0001](0001-g2-weight-semantics-computed-centrality.md) (which pinned the *semantics*
  and deferred the RDF carrier to "the first sub-decision of the build")

## Status

**accepted** (2026-12-11). Carries the ADR-0001 weight as a reified `spf:MilestoneContribution`
node, delivered first for activities (increment G2a).

## Context and problem statement

ADR-0001 fixed the weight semantics: `weight(E, M)` = how many of milestone `M`'s deliverables depend
on entity `E`, a derived, milestone-scoped `xsd:integer`. It explicitly left open *how a per-pair weight
is carried in RDF*, because a weight belongs to the `(entity, milestone)` pair, and a plain datatype
property has no pair to attach to. This ADR pins that carrier and the first increment's scope.

A further constraint surfaced while measuring: the weighted pairs are **not** the same set as the
existing `spf:activityReachesMilestone` edges (0.25.0). The weight is derived from
`deliverableMarksMilestone` ∘ `deliverableRequiresActivity`, a different provenance, so some weighted
`(activity, milestone)` pairs have no `activityReachesMilestone` edge to annotate, and vice versa. The
carrier therefore cannot assume a base edge already exists.

## Decision drivers

- **Carries a value on a pair, standalone.** The weight set does not coincide with any existing edge,
  so the carrier must stand on its own, not annotate an assumed edge.
- **Plain-RDF queryable.** The serving stack (an MCP dataset, design P3) must read it without RDF-star
  support.
- **Extensible to the other Q4 entity kinds.** ADR-0001 covers activities, skills, practices, and
  duties; the carrier chosen now must extend to them without rework, and should align with the planned
  `RACIAssignment` reification (design G3).
- **Single-owner / no-drift.** The weight is derived; it is materialized at build and must be held to
  the graph by a recompute-and-diff gate (ADR-0001 Confirmation), never hand-edited.

## Considered Options

- **Option 1 — Reified `spf:MilestoneContribution` node (chosen).** One node per weighted pair, with
  `spf:contributionFromActivity` (→ Activity), `spf:contributionToMilestone` (→ Milestone), and
  `spf:contributionWeight` (→ `xsd:integer`), all functional. Standalone (needs no base edge),
  plain-RDF queryable, and extends to other entity kinds by adding sibling `contributionFrom*`
  properties. Costs ~4 triples per weighted pair.
- **Option 2 — RDF-star annotation** `<< :A :activityReachesMilestone :M >> :weight N`. Compact, but it
  can only annotate a pair that already has that base edge — which the measured weight set does not
  match — and it requires RDF-star support in the serving stack. Rejected on both counts.
- **Option 3 — A datatype property on the activity (or the milestone).** e.g. `activityImportance N`.
  Cannot express a per-pair value (an activity has a different weight for each milestone), so it loses
  the milestone scoping ADR-0001 requires. Rejected.

## Decision outcome

**Chosen: Option 1 — a reified `spf:MilestoneContribution` node.**

Scope of this first increment (**G2a**): **activities only** (Q4's headline clause, "the most important
activities to each milestone's progress"). Skills, practices, and duties (Q4's second clause) are
built as later increments that add sibling `spf:contributionFromSkill` / `...Practice` / `...Duty`
properties to the same node shape — no rework of the carrier.

The `spf:milestone-all-milestones` aggregate is **excluded** from weights (it is not a progress
milestone; it would conflate a global sum with a per-milestone rank), consistent with how milestone
ordering (0.18.0) excluded it.

Mechanism: a generator reads the **built** sibling A-Box files (`deliverables.ttl`, `activities.ttl`,
`milestones.ttl`), recomputes every weight from the owned edges, and emits
`data/milestone-contributions.ttl` deterministically. A **recompute-and-diff gate** (the generator run
into a temp file, diffed against the committed file) fails closed on any mismatch, so a hand-edited or
stale weight cannot survive CI — this is how the materialized weight stays a pure function of the owned
edges (ADR-0001 Confirmation; design A1).

### Consequences

Good:

- Q4a ("most important activities to milestone M") is a single ranked lookup over
  `contributionToMilestone` / `contributionWeight`, no per-request computation.
- The weight cannot drift: the recompute-and-diff gate re-derives it every build and fails on any
  mismatch; the deliverable edges remain the sole owner.
- The node shape extends to skills / practices / duties and sits beside the planned G3 reification.

Bad / accepted costs:

- **Read-amplification.** ~4 triples per weighted pair (160 activity pairs → ~640 triples). Mitigated
  for the common "top activities for M" read by the per-milestone index the serving layer will build
  (design P5); the reified node is the owner, the index is the projection.
- **A stored count beside the rows it is computed from** — normally a data-ownership red flag. Accepted
  **only because** the recompute-and-diff gate makes divergence impossible; without that gate this would
  be drift. The gate is part of this change, not a follow-up.
- Weighted pairs that are not `activityReachesMilestone` edges (and vice versa) will coexist; that is
  expected — they answer different questions (what *reaches* a milestone vs. how much of its work
  *depends* on an activity) and neither is derived from the other.

### Confirmation

Held to the code by: the recompute-and-diff gate (a discriminating test fails if a committed weight is
altered), the generator's fail-closed killing tests, and a Q4a query-conformance test that asserts a
correctly-ranked non-empty answer and fails if the ranking is no-opped (`verifiable-quality-gates`).

## More information

- Implements [ADR-0001](0001-g2-weight-semantics-computed-centrality.md).
- Follow-on increments (G2b): `contributionFromSkill` / `...Practice` / `...Duty`, same node shape.
- Design context: `docs/design/deep-reasoning-serving-layer.md` §3 (G2), §5 (P3, P5), §6 (A1).
