# Design: deep-reasoning serving layer for the SPF ontology

Status: **DRAFT — for co-design review.** Not yet implemented. No Baserow, ontology, or
dataset change has been made. Each decision below becomes its own ADR when it is built.

This document is the design for answering a class of deep-reasoning questions over the SPF
ontology **as single lookups**, with three hard guarantees the data owner set: it must be
structurally impossible for the data to be **wrong**, to **slow down** the tools that read it,
or to be **inaccurate** (stale vs. its source).

---

## 1. The query catalog (the requirements)

These are the questions the layer must answer. They are the acceptance tests: each becomes a
committed query-conformance test (§6) that must return a correct-shaped answer, or CI fails.

- Q1. For a job function / duty, the skills, activities, deliverables, workshops, and
  milestones it owns.
- Q2. When **consulted** (RACI) on a duty, the skills needed for the activities/deliverables
  consulted on, and the milestones those feed.
- Q3. What a duty is **not** responsible / accountable / consulted / informed on
  (the negative space).
- Q4. The **most important** activities to each milestone's progress, and the
  practices/duties/skills needed to succeed at a milestone.
- Q5. How every one of the above **varies across project type, company type, industry, and
  milestone**.

## 2. Measured baseline (proven, this session)

| Fact | Value | Source |
|---|---|---|
| Stored triples / materialized (OWL-RL closure) | 16,224 → 56,617 | `scratchpad/materialize_edges.py` |
| Stored edge triples / materialized | 8,936 → 41,400 (4.6×) | same |
| Materialization wall-time (rdflib + owlrl, pure Python) | ~80–87 s | same |
| Ordered class-pairs connected | 81 / 841 = **9.6%** | `scratchpad/coverage_matrix.py` |
| Classes with individuals (post-reasoning) | 29 | same |
| RACI grain present | binary `Duty↔Activity` (consulted/accountable/informed) | coverage edge list |
| Context classes connected | **0** — ProjectType, CompanyType, JobIndustry, MaturityLevel, JobSpecialization are isolated | coverage isolation report |
| Weights present | none quantitative; `*Importance` props are **prose**; only `dutyCoreSkill`/`Foundational` tiering weights anything | `spf-ontology.ttl` + `data/*.ttl` values |

## 3. The five gaps (× three layers)

| Gap | Baserow (source of truth) | Ontology (T-Box) | MCP dataset (served) | Serves |
|---|---|---|---|---|
| **G1 Context edges** | link tables Activity/Duty/Deliverable ↔ ProjectType, CompanyType, Industry — **as deltas** (§5 P2) | object properties + inverses, one owner each | materialized | Q5 |
| **G2 Weights** | numeric columns for *relative* importance (per edge, not per entity) | `xsd:decimal` datatype props on the edge/reified node | carried through | Q4 |
| **G3 RACI-in-context** | one RACI-assignment table (role × RACI-type × activity × deliverable × milestone × context) | a `RACIAssignment` reification class + chain axioms | reified nodes **+ flat projections** (§5 P5) | Q2, Q3, Q5 |
| **G4 Closed-world contract** | — | certified-complete subgraph markers | precomputed complements | Q3 |
| **G5 Targeted materialization** | — | per-catalog CONSTRUCT rules (not full closure, §5 P1) | built artifact | all |

## 4. Correctness — "structurally impossible to get wrong"

The repo's existing discipline, extended to every new fact:

- **Single owner per fact.** Each new column/edge is written in exactly one place; everything
  else points or derives. (Existing drift-gate pattern, per owned column.)
- **Derive-don't-store for composites.** RACI-in-context flat edges, context-resolved answers,
  and complements are DERIVED from owners, never hand-entered.
- **Query-conformance gate (new).** Each Q1–Q5 is a committed test asserting a correct-shaped,
  non-empty answer against a fixture, discriminating (fails if the rule is no-opped). This is
  `verifiable-quality-gates` applied to the query catalog.
- **Completeness gate (new, for G4).** A closed-world subgraph is only queryable for "NOT"
  once a gate certifies it complete for the entities in scope; otherwise negative answers are
  refused, never guessed (honours the Open World Assumption).

## 5. Performance & scalability — the skeptical audit of my own design

My first sketch (full OWL-RL closure + fully-crossed reified context) **does not scale**.
Corrections, each a design rule:

- **P0 — Don't overstate the compute crisis (honest correction).** The measured ~87 s is
  rdflib + owlrl in **pure Python**, ~1.9k triples/s — a tooling artifact, not a floor. A real
  engine (Oxigraph/Jena/GraphDB) does OWL-RL and SPARQL property-paths orders of magnitude
  faster. So the case for materialization is **the consumer** (an LLM pays to plan and chain a
  multi-hop traversal; a reasoner does not — zero LLM cost), not that the build is impossibly
  slow. `observed` (87s) + `documented` (engine throughput).

- **P1 — Materialize only the catalog's predicates, via targeted SPARQL CONSTRUCT.** NOT the
  full OWL-RL closure (which entails thousands of triples nobody queries). One bounded CONSTRUCT
  per derived predicate keeps the build near-linear in the facts that matter. (Revises G5.)

- **P2 — Context is stored as sparse DELTAS, never a cross-product.** This is the make-or-break
  decision. A naive context-qualified graph multiplies every edge by |projecttype × companytype
  × industry| = up to **5 × 4 × 29 = 580×** — catastrophic. Instead: store the context-INVARIANT
  base once, and store ONLY the exceptions where a context changes the answer. "In a startup" =
  base ∪ startup-deltas. Near-linear instead of 580×.
  - **Make-or-break assumption (`not-assessed`): context variation is sparse** — most facts
    hold regardless of industry. If the domain truth is that a UX designer's skills genuinely
    differ across all 29 industries, deltas don't save you and the layer is inherently large.
    **This must be validated against real source data before building G1/G5.** The delta
    *structure* is safe to adopt regardless (a dense case just fills more deltas); the
    *scalability promise* depends on sparsity holding.

- **P3 — Serve from an indexed store, not a whole-graph load per query.** Precomputed per-entity
  JSON (or SQLite/Oxigraph) keyed by subject, so a consumer lookup is a key fetch, O(1), not a
  scan or an in-memory parse of the whole TTL.

- **P4 — Precompute complements and context-resolved answers.** The "NOT involved" (G4) and
  "in a startup" (G5) answers are computed at BUILD time and stored, so closed-world set math and
  context resolution never run per request — otherwise they reintroduce exactly the per-request
  cost we're removing.

- **P5 — Reify for truth, project for reads.** A reified RACI node costs 5–7 triples per fact
  (read-amplification). Keep the reified node as the owner, and ALSO materialize flat binary
  projections (derived from it) for the common 2-hop questions, so consumers don't join through
  the reification for simple lookups. Both exist; the projection is derived, so single-owner holds.

- **P6 — Budget the build; gate it.** Measure materialization time as data grows and set a build
  budget (e.g. < N minutes) as a gate, so a change that makes the build super-linear fails CI
  instead of silently getting slow. Targeted CONSTRUCT (P1) + deltas (P2) keep it in budget.

## 6. Accuracy — "structurally impossible to be stale/inaccurate"

The served dataset is a **cache** of the source; a cache's risk is divergence.

- **A1 — Served artifact is a pure function of source, byte-reproducible.** Regenerated
  wholesale from Baserow exports, never hand-edited; a gate re-derives and diffs, failing on any
  mismatch (the existing build-reproducibility discipline, extended to the served layer).
- **A2 — Completeness gate (G4)** so negative/closed-world answers are only served over a
  subgraph certified complete.
- **A3 — Drift gate per owned column** (the existing pattern) so two copies of a fact can never
  silently disagree.

## 7. Build order (proposed)

1. **Validate P2's sparsity assumption** against real source data (the make-or-break). Measure
   how many facts actually vary by project type / company type / industry.
2. **G1 context edges** (delta-structured) — unblocks the "by type" half of Q3–Q5.
3. **G2 weights** — makes Q4's "most important" rankable.
4. **G3 RACI-in-context** (reify + project) — the full consult/accountable/informed web.
5. **G5 targeted materialization** + **G4 complements** + indexed serving — makes all of it
   single-lookup.
6. Query-conformance + completeness + build-budget gates wired into CI alongside each step.

Each step ships its own ADR and its own gates; nothing merges until its gate proves it.

## 8. Open questions for co-design

- Q-A: Is context variation sparse enough for deltas (P2)? Needs the data owner's read + a
  measurement on real source columns (which do not exist yet).
- Q-B: Scope of context — do we need all three of project type × company type × industry at
  once, or is one of them the dominant axis to start with?
- Q-C: Weight semantics (G2) — is "importance to a milestone" a hand-entered number, or a
  computed centrality (count of downstream dependencies)? The former is source-owned; the latter
  is derived and needs no new Baserow column. **Resolved (proposed) in
  [ADR-0001](../adr/0001-g2-weight-semantics-computed-centrality.md): computed centrality,
  milestone-scoped dependency count, derived and gated.**
- Q-D: Serving substrate — precomputed JSON per entity (simplest for an MCP) vs. an embedded
  triplestore (richer queries). Affects P3.

---

## 9. Company-type axis — measured source findings (chosen first axis)

Decided in co-design: **start with the Company Type axis** (it carries specific deliverables and
stakeholders that tie to roles), and **weights = computed centrality** (derived, no new column).
The weight measure is pinned in [ADR-0001](../adr/0001-g2-weight-semantics-computed-centrality.md)
(milestone-scoped dependency count; proposed, awaiting ratification).

The links already exist in the **source** (`company_type.csv`, `stakeholders.csv`) but were never
imported — 0.20.0 brought company types in as **labels only**. Proven by reading the source:

**`company_type.csv`** (4 rows) — columns `Key Project Deliverables for This Environment`, `Stakeholders`:

| Company Type | Key deliverables (signature) | Stakeholders |
|---|---|---|
| In-house | Business Plan, Go-To-Market Plan | End-user, Internal Teammate, Cross-functional, Customer |
| Agency | Project Hand-off, Statement of Work | Client, End-user, Internal Teammate, Cross-functional, Customer |
| Freelance & Consulting | Project Hand-off, Statement of Work | Client, End-user, Customer |
| Startup | Pitch Deck | End-user, Internal Teammate, Cross-functional, Customer |

**`stakeholders.csv`** (5 rows) — columns `Relevant Company Types`, `Deliverables`, `Workshops`.

**Density: the delta model is VALIDATED (`observed`).** The data is base + sparse deltas, not a
dense cross-product:
- **Invariant base**: End-user and Customer are stakeholders of all 4 company types; Acceptance
  Criteria is a deliverable of all 5 stakeholders.
- **Company-type-specific deltas** (few, distinctive): signature deliverables differ per type
  (Pitch Deck = startup, Business Plan = in-house, SOW/Hand-off = agency+freelance); Client is a
  stakeholder only for agency + freelance. So P2's sparsity assumption holds on this axis.

**Tie-back to roles already has its second hop.** `Deliverable →producedBy→ JobFunction` exists
(259 edges, measured). So once `CompanyType →keyDeliverable→ Deliverable` is built, "which roles
produce a startup's Pitch Deck" is a 2-hop lookup. Same via `Stakeholder → Deliverable/Workshop`.

**What G1-companytype actually requires:**
1. **Build the `Stakeholder` class** (it does not exist in the ontology yet — self-owned facts:
   label, description). This is a prerequisite, not optional.
2. `spf:companyTypeKeyDeliverable` — owner: `company_type."Key Project Deliverables"`.
3. `CompanyType ↔ Stakeholder` — **GOTCHA: two source copies** of the same relation
   (`company_type."Stakeholders"` AND `stakeholders."Relevant Company Types"`). Pick ONE owner,
   drift-gate or derive the other — the exact Activity↔Milestone single-source pattern.
4. `spf:stakeholderDeliverable` — owner: `stakeholders."Deliverables"`.
5. `spf:stakeholderWorkshop` — owner: `stakeholders."Workshops"`.
6. Referential gate: every deliverable/workshop name above must resolve to an existing
   individual (e.g. "Pitch Deck", "Acceptance Criteria", the workshop templates).

Revised build order: **Stakeholder class → CompanyType→Deliverable + CompanyType↔Stakeholder
(single-owned) → Stakeholder→Deliverable/Workshop → centrality weights → materialization.**
