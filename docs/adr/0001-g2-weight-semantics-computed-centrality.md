# 1. G2 importance weights = computed centrality

- Date: 2026-12-11
- Deciders: data owner (Morgan), ontology build
- Context doc: [`docs/design/deep-reasoning-serving-layer.md`](../design/deep-reasoning-serving-layer.md) §3 (G2), §8 (Q-C), §9

## Status

**accepted** (2026-12-11, ratified by the data owner). The milestone-scoped dependency-count measure
is the agreed semantics for G2 weights. The build pass that adds the weights and their gates (see
Confirmation) is authorised, but its scheduling relative to the connectivity backlog (building the
`Project` and `Tool` classes and the remaining cross-class link passes) is the owner's call.

## Context and problem statement

The serving layer must answer Q4: *"the most important activities to each milestone's progress,
and the practices / duties / skills needed to succeed at a milestone."* Ranking "most important"
needs a quantitative weight. Today there is none: the `*Importance` properties are **prose**, and
only the `dutyCoreSkill` / `dutyFoundationalSkill` tiering carries any ordering (measured baseline,
design §2). So Q4 cannot be answered quantitatively.

Co-design already settled the *direction* (design §9): **weights are computed centrality, derived,
with no new Baserow column** (resolving open question Q-C). What this ADR pins is the part still
open: **what the weight actually measures**, and the mechanism that keeps it correct and fast.

The hard constraint is the repo's standing discipline: a weight must have **one owner** and must be
a **pure function of already-owned edges** (derive-don't-store), so it can never drift from the
graph it summarises. A hand-entered weight, or a stored number that disagrees with the edges it
ranks, is exactly the anti-pattern every prior pass has gated against.

## Decision drivers

- **Answers Q4 as asked.** Q4 is milestone-scoped ("to each milestone's progress"), so a weight
  that is only global cannot answer it.
- **No new source column; no hand-entered numbers.** Ratifies Q-C. The weight is derived from the
  existing graph, so there is nothing new to curate and nothing to drift.
- **Single owner / byte-reproducible.** The weight is a function of owned edges, recomputed on every
  build and diffed, so it is structurally impossible for a weight to disagree with its edges.
- **Build-time, not per-request.** Weights feed materialization (design P1, P4); computing them once
  at build keeps the consumer lookup O(1).
- **Honest about what centrality can and cannot claim.** A dependency count is a *proxy* for
  importance, not a measurement of it; the design must not pretend otherwise.

## Considered Options

- **Option 1 — Milestone-scoped dependency count (recommended).** For an entity E and a milestone M,
  the weight is the number of M's deliverables whose dependency set includes E — derived from edges
  already on `main`: `deliverableMarksMilestone` (0.24.0) composed with `deliverableRequiresActivity`
  (0.10.0) for activities, and further with the derived `deliverableRequiresSkill` /
  `deliverableInvolvesPractice` chains for skills / practices, and `deliverableServesStakeholder`
  (0.30.0) / duty ownership for the other Q4 entities. One weight per (entity, milestone) pair.
- **Option 2 — Global downstream degree centrality.** One scalar per entity = its total count of
  downstream dependents (an activity's weight = how many deliverables require it, etc.). Simplest;
  the verbatim "count of downstream dependencies."
- **Option 3 — Hand-entered importance numbers (a new Baserow column).** A curated 1–5 (or 0–1)
  per edge.
- **Option 4 — Keep the prose `*Importance` properties only (status quo).**

## Decision outcome

**Chosen: Option 1 — milestone-scoped dependency count**, because it is the only option that answers
Q4's milestone-scoped question while staying fully derived (no new column, no drift surface).

Precise definition (to be enforced by the build, not re-litigated later):

> For a target entity `E` and a milestone `M`, `weight(E, M)` = the count of distinct deliverables
> `D` such that `D deliverableMarksMilestone M` **and** `E` is in `D`'s owned dependency set for its
> kind (an activity `D requires`; a skill / practice `D` requires via the existing derivation chains;
> a stakeholder `D serves`; a duty that owns `D`). The weight is a non-negative `xsd:integer`
> (relative within a milestone; consumers normalise if they want 0–1).

Mechanism:

- **Derived, computed by a build generator** from the edges above — never hand-entered, never a new
  source column.
- **Carried on a reified contribution node** (`spf:MilestoneContribution`, subject = the
  (E, M) pair, carrying `spf:contributionWeight xsd:integer`), consistent with the design's "xsd:decimal
  on the edge / reified node" (G2) and with the planned `RACIAssignment` reification (G3). The exact
  carrier (reified node vs. RDF-star vs. a datatype property on an existing `*ReachesMilestone` edge)
  is the **first sub-decision of the build ADR**; this ADR pins the *semantics*, not the serialization.
- **Byte-reproducible and gated.** A build gate recomputes every weight from the owned edges and
  diffs; any mismatch fails closed (design A1). A query-conformance test asserts Q4 returns a
  correctly-ranked, non-empty answer and is discriminating (fails if the ranking rule is no-opped;
  per `verifiable-quality-gates`). A build-budget gate (design P6) keeps the computation in budget.

### Consequences

Good:

- Q4 becomes rankable, per milestone, with zero new source data and zero curation burden.
- Weights cannot drift: they are recomputed and diffed every build, owned by the graph structure.
- Sets up G5 materialization — the weights are exactly the kind of build-time derived fact P4 serves.

Bad / accepted costs:

- **Centrality is a proxy, not ground truth.** "The most deliverables depend on it" is not the same
  claim as "the domain expert considers it most important." We accept the proxy because it is
  transparent and re-derivable; if the owner later wants to override specific rankings, that is a
  *new* owned fact and a superseding ADR, not an edit to a computed weight.
- **Per-(entity, milestone) volume.** One weight per pair is more triples than a per-entity scalar;
  a reified carrier adds 3–5 triples per weight (read-amplification), mitigated by the design's P5
  flat projections for the common 2-hop reads.
- **Definition coupling.** The weight's value depends on which edges count as "a dependency"; that
  set is pinned above and must be kept in step with the derivation chains it reads (the build gate
  enforces this by recomputation).
- Option 2 (global degree) is **rejected for now** because it does not answer Q4's milestone scope;
  if a global ranking is later wanted it is a cheap addition, not a replacement.
- Option 3 (hand-entered column) is **rejected**: it reintroduces curation and a drift surface, and
  Q-C already ruled it out. Option 4 (status quo) is **rejected**: prose is not rankable.

### Confirmation

The decision is held to the code by: the recompute-and-diff build gate (weights = recomputed counts,
fail-closed), the Q4 query-conformance test (discriminating), and the build-budget gate. Until those
gates exist the decision is `proposed`, not `accepted`; ratifying this ADR authorises the build that
adds them.

## More information

- Supersedes nothing (first ADR).
- Design context: `docs/design/deep-reasoning-serving-layer.md` — §3 (the five gaps), §5 (P1/P4/P5/P6
  performance rules), §8 Q-C (weight semantics, the question this ADR closes), §9 (company-type axis).
- Follow-on: a build ADR will pin the RDF carrier and the generator, and record the measured build
  time against the budget.
