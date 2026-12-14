# Changelog

All notable changes to the SPF ontology are recorded here.

## [0.40.0] — DRAFT (unreleased)

**Milestone-edge correction** — restores 4 `spf:activityReachesMilestone` edges that
0.39.0 dropped by reconciling a drift the wrong way. Data-only; no T-Box or generator
change (`spf:activityReachesMilestone` was already declared).

- **What was wrong**: during 0.39.0 a pre-existing 5-edge activity↔milestone drift was
  reconciled on a blanket "activity side is authoritative" rule. But the activity-side
  owner cells for `card-sorting` and `prototype-concept-testing` were **blank**, so that
  rule stripped 4 genuine edges instead of adding them. A blank owner cell is incomplete,
  not authoritative.
- **The correction**: reviewed per-edge with the data owner. All 5 edges are genuine, so
  both sides were completed to agree. `activities.csv` "Milestones" was filled in for
  `card-sorting` and `prototype-concept-testing` with Continuous Discovery + Acceptance
  Testing (the 4 missing edges); `milestones.csv` "Activities" for Implement gained
  `Rapid Ideation` (the 5th edge, already stored on the activity side).
- **Data** (`data/activities.ttl`): `spf:activityReachesMilestone` **142 → 146**, drift 0.
  Regenerated from corrected source, byte-reproducible. The diff is exactly the 2 new
  subject lines (4 edges); nothing else changed.
- **Owed upstream**: the same 5 links must be set in Baserow so a CSV re-export does not
  regress them.

Verified: `check_ontology.py` (45 facts, 98 predicates, 26 classes),
`check_source_fidelity.py` (12 must-agree, drift 0), `tests/test_gates.py` (487/487),
byte-reproducibility, and a fresh-context judge-arch review — all pass. No ADR (a data
correction restoring the owner-plus-drift-gate invariant, not a new decision).

## [0.39.0] — DRAFT (unreleased)

**Activity → Tool cross-class link** — the first link into the Tool class (built in
0.38.0), connecting what was a self-owned island. Populates the already-declared
`spf:activityUsesTool` (inverse `spf:toolUsedBy` declared but **not stored** —
free via `owl:inverseOf`).

- **Data** (`data/activities.ttl`): **231** `spf:activityUsesTool` edges across 99 of
  100 activities, from `activities.csv` → "Possible Tech Fleet Tools to Perform the
  Activity". Every tool name resolves to one of the 17 Tool individuals (0 unresolved).
  Byte-reproducible.
- **Owner + drift gate**: the activity side owns the fact. The tool side keeps a second
  manual copy (`tools.csv` → "Common Tasks Using the Tool", one activity list per tool);
  the two **agree exactly (231 == 231 edges)**, and the generator fails closed on ANY
  disagreement — the same contract as the existing activity↔milestone gate.
- **Generator** (`tools/build_activity_instances.py`): loads `data/tools.ttl`, resolves
  and fails closed on an unknown tool, a missing tools input, or any activity↔tool drift.
- **Registry** (`ontology/source-of-truth.json`): new fact `activity-uses-tool`
  (`activityUsesTool`), owner column disjoint from the declared duplicate; stored links
  44 → **45**.
- **Tests** (`tests/test_gates.py`): activity→tool cases added to the activity section
  (control emits the link + inverse-not-stored, blank-tools-allowed, unknown-tool,
  activity↔tool drift, missing tools.ttl/tools.csv, tools.ttl-types-no-Tool). FLOOR 480 → 487.
- **Source reconciliation (flagged; corrected in [0.40.0])**: the build surfaced a
  **pre-existing** 5-edge activity↔milestone drift that had reappeared in the source since
  the 0.27.0 reconciliation (`card-sorting` / `prototype-concept-testing` → acceptance-testing &
  continuous-discovery on the milestone side only; `rapid-ideation` → implement on the
  activity side only). It was first reconciled on a blanket "activity side is authoritative"
  rule (4 removals + 1 addition). **That direction was wrong**: the activity-side owner cells
  were blank, so the rule dropped 4 genuine edges. See [0.40.0], which completes both sides
  to agree (4 edges added, not removed). **The same fix is owed upstream in Baserow** so a
  re-export does not regress it.

Verified: `check_ontology.py` (45 facts, 98 predicates, 26 classes),
`check_source_fidelity.py` (12 must-agree), `tests/test_gates.py` (487/487),
byte-reproducibility, and a fresh-context judge-arch review — all pass. No ADR (a
cross-class link pass applying the settled owner-plus-drift-gate pattern).

## [0.38.0] — DRAFT (unreleased)

The **Tool class gets its instance data** (`data/tools.ttl`). `spf:Tool` was already
declared in the schema but had no individuals; this pass brings in the 17 tools from
`tools.csv` with their self-owned facts.

This follows the established one-class-at-a-time, self-owned-first pattern (as used for
JobIndustry 0.21.0, JobSpecialization 0.26.0, Stakeholder 0.28.0): each tool's own
written facts only, every cross-class link deferred to its own later pass with its own
single-source analysis.

Each tool carries:
- `rdfs:label` ← "Tool Name" (required, 17/17)
- `rdfs:comment` ← "Tool Description" (required, 17/17)
- `spf:toolCategory` ← "Category" (required, 17/17) — **new** datatype property
- `spf:toolFeatures` ← "Tool Features" (required, 17/17) — **new** datatype property
- `spf:toolDirectCompetitors` ← "Tool Direct Competitors" (optional, 12/17) — **new**
  datatype property
- `rdfs:seeAlso` ← "Tool URL" (homepage) and "Where Can I Learn More?" (docs), each
  optional (12/17), emitted as labelled URI-node web resources (the learn-more pattern)

- **Schema** (`ontology/spf-ontology.ttl`): 3 new `owl:DatatypeProperty` declarations
  (`toolCategory`, `toolFeatures`, `toolDirectCompetitors`), each `rdfs:domain spf:Tool`,
  under a new TOOL ATTRIBUTES note; version 0.37.0 → 0.38.0.
- **Data** (`data/tools.ttl`, new): 17 tools, 63 written fields, 24 `rdfs:seeAlso` web
  resources (23 distinct URLs). Byte-reproducible (recompute → no diff).
- **Generator** (`tools/build_tool_instances.py`, new): fail-closed on a missing input,
  schema drift (missing class or a prose property of the wrong shape/domain), a
  header-only file, a missing column, a non-`Tool` `Data Type`, a blank required field, a
  slug collision, a blank name with other data, an undecodable file, or a non-blank URL
  cell with no http(s) URL.
- **Tests** (`tests/test_gates.py`): a new generator section (18 cases — control, an
  optional-fields-blank control that discriminates required from optional, and 15
  fail-closed planted violations incl. a URL-without-http case). FLOOR 462 → 480.
- **Registry unchanged**: the Tool facts are all literal or `rdfs:seeAlso` to external
  URIs — **no stored entity→entity spf: link** — so the source-of-truth registry needs no
  new entry and the keystone is unaffected. `spf` classes in data: 25 → **26**.

**Deferred** (each its own later pass): the tool's logo image ("Tool Logo", a messy
filename + S3 URL), and every cross-class link — the activities it is used for ("Common
Tasks Using the Tool" → `spf:activityUsesTool`/`toolUsedBy`, already declared in the
schema), the roles that use it ("Roles" → JobFunction), the deliverables it helps make
("Deliverables"), and the reverse `duties."Unique Required Tools"` → Tool (which may be a
duplicate of the forward link and need a drift gate). Until those links land, Tool is a
self-owned (unconnected) class, like JobIndustry.

No ADR: this is a faithful application of the settled self-owned-class pattern, not a new
architectural decision (consistent with the prior ADR-less class builds).

Verified: `check_ontology.py`, `check_source_fidelity.py`, `tests/test_gates.py`
(480/480), and a fresh-context judge-arch review all pass.

## [0.37.0] — DRAFT (unreleased)

The duty→deliverable duplicate's cross-check is implemented, closing the last
`documented` gap in the source-of-truth registry. See
[ADR-0006](docs/adr/0006-duty-deliverable-reverse-fidelity-check.md).

`spf:dutyResponsibleForDeliverable` is owned by `duties.csv` "Responsible Deliverables"
(133 edges). ADR-0004 registered a known duplicate — `deliverables.csv` "Duty Who Owns
the Deliverable", a per-row reverse pointer naming each deliverable's owning duty — but
left its cross-check `documented` (unimplemented). Measured drift: the duplicate asserts
7 edges the owner lacks and the owner asserts 14 the duplicate lacks (21 of 140 union
edges, the documented ~15%). The duty side is sole owner.

This is governance/check-only: **no T-Box term and no A-Box data change.** All gated
content is byte-identical except the version string.

- **New `owner-superset-reverse` cross-check** (`tools/check_source_fidelity.py`). It
  normalizes both the owner list column and the reverse per-row pointer to
  `(duty, deliverable)` edges, requires the owner to be a superset of the duplicate except
  an explicit 7-edge allowlist, fails on any new drift, fails if a pointer names a
  non-existent duty (referential integrity), reports a reconciled allowlist edge so the
  list can shrink, and reports the 14 owner-only edges as acceptable (the owner is
  authoritative). Generalizes the retired role→activity `owner-superset` gate to the
  common "child names its parent" reverse shape.
- **Registry** (`ontology/source-of-truth.json`): the `duty-responsible-for-deliverable`
  fact's duplicate moves from `check: "documented"` to `owner-superset-reverse`, carrying
  `owner_key_column`, `dup_subject_column`, `dup_pointer_column`, and the 7-edge allowlist
  (one Project Management edge, six UX Design edges). The registry's `documented`-duplicate
  count is now 0.
- **Schema** (`ontology/spf-ontology.ttl`): version markers bumped 0.36.0 → 0.37.0. No
  other change.
- **Tests** (`tests/test_gates.py`): section 17 gains 7 discriminating cases for the
  reverse check (control within owner; owner holds edges the duplicate omits passes and is
  reported — the owner-superset asymmetry; new un-allowlisted drift fails; allowlisted drift
  passes; pointer to a non-existent owner fails; missing owner key column and missing
  duplicate pointer column each fail closed). FLOOR 455 → 462.
- **ADR-0006** records the decision, the owner-superset (not `must-agree`) asymmetry, and
  the honest limits (runs at build time not CI; freezes drift, does not resolve it;
  upstream reconciliation remains the deepest fix).

Verified (observed): `python tools/check_source_fidelity.py` exits 0 with the 7-edge
allowlist and reports the 14 owner-only edges; dropping any one allowlist edge produces a
NEW-drift failure. `python tools/check_ontology.py` and `python tests/test_gates.py` pass.

## [0.36.0] — DRAFT (unreleased)

A job function's required activities become DERIVED, not stored. See
[ADR-0005](docs/adr/0005-jobfunction-requires-activity-derived-from-duties.md).

In the framework's Baserow, `job_functions."Required Activities"` is a **Lookup**
rolled up through the row's duties, not a hand-kept list — so storing it stored a
rollup free to drift from the duty data. By the maintainer's definition, a job
function's required activities are the activities its duties are **Responsible or
Accountable** for (the R and A of the duties' RACI; Consulted and Informed excluded),
which the ontology already stores per duty. So the link is now derived and never stored.

- **`spf:jobFunctionRequiresActivity` is now DERIVED** (`ontology/spf-ontology.ttl`),
  via two `owl:propertyChainAxiom`s — `( jobFunctionComprisesDuty dutyComprisesActivity )`
  (Responsible) and `( jobFunctionComprisesDuty dutyAccountableForActivity )`
  (Accountable) — mirroring the `spf:dutyRequiresSkill` multi-chain pattern. The free
  inverse is kept. It was stored (242 edges) through 0.35.0.
- **`spf:jobFunctionInvolvesPractice` rechained** to two three-link chains through the
  same duty relations (`… dutyComprisesActivity activityInvolvesPractice` and
  `… dutyAccountableForActivity activityInvolvesPractice`), so every chain still bottoms
  out in stored properties for the gate's per-chain ≥1 check.
- **`tools/build_jobfunction_instances.py`**: `jobFunctionComprisesDuty` is now the job
  function's one owned link; "Required Activities" and "Practices" are left as unconsumed
  source columns. `data/job-functions.ttl` regenerated (no stored
  `jobFunctionRequiresActivity`).
- **`ontology/source-of-truth.json`**: the `jobfunction-requires-activity` entry is
  removed (a derived predicate stores nothing), which also removes the 21-edge allowlist
  and the `agile_methodologies` duplicate record. The registry now holds 44 stored links
  (was 45). The role→activity drift ADR-0004 allow-listed is now **structurally
  impossible**: because the predicate carries a property chain, the gate rejects any
  stored occurrence, so no future agent can build it from the `agile_methodologies`
  columns.
- **Data effect**: required activities go from 242 stored to **313** derived edges (+76,
  −5). Superset of the old set for every role except UI Designer, which sheds 5 hand-list
  activities its duties are not Responsible or Accountable for.
- `tests/test_gates.py`: a killing test added — a planted stored
  `spf:jobFunctionRequiresActivity` triple must fail the gate as derived-must-not-be-
  stored; the job-function generator's "empty owned link" case now empties the duties
  (its one owned link), and its "practices unfaithful" case is dropped (practices is no
  longer a column the generator proves-and-drops). `FLOOR` stays 455.
- New ADR-0005 (accepted). Schema version 0.35.0 → 0.36.0.

## [0.35.0] — DRAFT (unreleased)

Source-of-truth governance layer. No T-Box terms and no A-Box data change; this
release adds the machinery that makes cross-source drift structurally impossible.
See [ADR-0004](docs/adr/0004-source-of-truth-registry.md).

- **New `ontology/source-of-truth.json`** — a committed registry of every stored
  entity-link predicate (45 today), each classified (`source` / `controlled` /
  `computed` / `internal`) with its one owner column and any known duplicate columns.
  It is the single place that records which source column owns which fact, replacing
  knowledge that was scattered across fourteen generators' ad-hoc mirror checks.
- **`tools/check_ontology.py` keystone rule (CI, repo files only).** Every stored
  entity-link predicate in the data must be registered exactly once; every registered
  predicate must be declared in the schema; and the set of owner columns and the set of
  declared-duplicate columns must be **disjoint** — so a column known to be a duplicate
  of one fact can never be registered as another fact's owner, and a new stored link
  cannot be committed without declaring its single owner.
- **New `tools/check_source_fidelity.py` (build-time, needs the framework CSVs).** For
  every declared duplicate it reads the owner and the duplicate column from the CSVs and
  fails closed on undeclared drift. The role→activity duplicate found this session (the
  `agile_methodologies.csv` per-role "<Role> Tasks" columns duplicate
  `job_functions.csv` "Required Activities") is registered with its 21 drifting edges
  recorded in an explicit allowlist; a 22nd drift edge fails the check, and a reconciled
  edge is reported so the allowlist can shrink.
- `tests/test_gates.py` section 17 added (14 cases: the keystone's control plus killing
  tests for an unregistered stored link, a column that is both owner and duplicate, a
  double-registered predicate, a registered-but-unstored predicate, and a dropped fact;
  and the fidelity check's control, allowlisted-drift pass, new-drift fail, non-generic
  duplicate, and two missing/unmatched-column failures). `FLOOR` 441 → 455.
- New ADR-0004 (accepted) records the decision, the two-tier enforcement, and the
  honest limits (the deepest fix is upstream in Baserow; the registry makes the ontology
  immune and surfaces the drift). Schema version 0.34.0 → 0.35.0 (version marker only).

## [0.34.0] — DRAFT (unreleased)

G2b — milestone-contribution weights for **skills, practices, and duties** (extends
the activity weights from G2a / 0.31.0). See [ADR-0003](docs/adr/0003-g2b-skill-practice-duty-milestone-contributions.md).

- **New `spf:contributionFromSkill` / `spf:contributionFromPractice` /
  `spf:contributionFromDuty`** (each `owl:FunctionalProperty`, domain
  `spf:MilestoneContribution`, range the kind's class) — sibling properties on the
  same reified node shape as `spf:contributionFromActivity` (ADR-0002). The
  `spf:contributionWeight` definition is generalised to all four kinds.
- Weights follow ADR-0001's measure (count of a milestone's deliverables that depend
  on the thing), computed as a pure function of **stored owned edges**:
  - **Skill** — through `deliverableRequiresActivity ∘ activityRequiresSkill`.
  - **Practice** — through `deliverableRequiresActivity ∘ activityInvolvesPractice`.
  - **Duty** — through `dutyResponsibleForDeliverable`.
  A deliverable reaching a skill/practice through several activities counts once
  (the measure is distinct deliverables). Totals from the real data: 146 activity +
  370 skill + 56 practice + 39 duty = 611 contribution nodes; the `All Milestones`
  aggregate stays excluded for every kind.
- `tools/build_milestone_contributions.py` refactored to a kind-table computing all
  four kinds through one path. **The 146 activity nodes are byte-identical** to
  0.31.0 (verified by comparing the weight set before/after); new kinds carry a kind
  tag in their IRI (`contribution-skill-…`, `-practice-…`, `-duty-…`) so IRIs stay
  distinct across kinds, while activity IRIs are unchanged (ADR-0003).
- `tests/test_gates.py` section 16 extended (13 new cases: a hand-worked control
  weight per new kind, the independent recompute widened to all four kinds, and
  killing tests for schema shape, a drained composing edge per kind, a dangling
  target per kind, and empty target A-Boxes). `FLOOR` 427 → 440.
- New ADR-0003 (accepted) records the composing edges, the scope (skill/practice/duty,
  not stakeholder), and the IRI-tagging choice. Schema version 0.33.0 → 0.34.0.

## [0.33.0] — DRAFT (unreleased)

JobSpecialization → ProjectType link — the second **connectivity** pass, giving the
specialization class a second edge into the central spine.

- **New `spf:specializationInvolvedInProjectType`** (JobSpecialization → ProjectType),
  inverse `spf:projectTypeInvolvesSpecialization` (not stored). **Owned** on the
  specialization side (`job_specializations."Project Types"`, 59 edges). A second
  source copy, `project_types."Key Specializations Involved"`, **agrees exactly today**
  (59 = 59) and is used only as a hard bidirectional **MIRROR gate**, never written.
- `tools/build_jobspecialization_instances.py` refactored so the mirror-gated link
  logic lives in one place (a `LINKS` table plus `owner_edges` / `mirror_edges` /
  `check_mirror` helpers) instead of being duplicated per link. The activity link
  (0.32.0) now flows through the same path; its 146 output triples are byte-identical
  to before the refactor (only statement terminators shift where a project-type clause
  follows). The new link enforces, fail-closed before any write: schema shape,
  referential integrity (project types loaded from the built `data/project-types.ttl`),
  the mirror gate (both directions), and an unknown-specialization guard.
- `tests/test_gates.py` section 14 extended (9 new cases: the owned-link CONTROL plus
  killing tests for schema shape, unknown project type, both mirror directions, a
  missing mirror column, an unknown specialization, and a missing / empty ProjectType
  A-Box). `FLOOR` 418 → 427.
- Schema version 0.32.0 → 0.33.0. The remaining JobSpecialization links (roles in
  three disagreeing source columns) stay deferred.

## [0.32.0] — DRAFT (unreleased)

JobSpecialization → Activity link — the first **connectivity** pass, pulling the
previously isolated JobSpecialization class into the central Activity spine.

- **New `spf:specializationFocusesOnActivity`** (JobSpecialization → Activity),
  inverse `spf:activityCallsForSpecialization` (not stored). **Owned** on the
  specialization side (`job_specializations."Specialization Tasks"`, 146 edges);
  definitions taken verbatim from the data-types matrix ("A specialization focuses a
  person on a specific set of activities." / "Some activities call for a particular
  specialization."). A second source copy, `activities."Associated Job
  Specializations"`, **agrees exactly today** (146 = 146) and is used only as a hard
  bidirectional **MIRROR gate**, never written.
- `tools/build_jobspecialization_instances.py` extended to populate the link into
  `data/job-specializations.ttl` and to enforce, fail-closed before any write:
  schema-shape of the new property, referential integrity (every named activity
  resolves to a built individual in `data/activities.ttl`, read via rdflib), the
  activity mirror gate (both directions), and an unknown-specialization guard on the
  activity-side column. Byte-reproducible.
- `tests/test_gates.py` section 14 extended (9 new cases: the owned-link CONTROL plus
  killing tests for schema shape, unknown activity, both mirror directions, a missing
  mirror column, an unknown specialization, and a missing / empty activities A-Box).
  `FLOOR` 409 → 418.
- Schema version 0.31.0 → 0.32.0. The remaining JobSpecialization links (roles in
  three disagreeing source columns, project types) stay deferred.

## [0.31.0] — DRAFT (unreleased)

Milestone-contribution weights — the first increment (G2a, activities) of the
deep-reasoning serving layer's computed-centrality weights. Decisions recorded in
`docs/adr/0001` (the measure) and `docs/adr/0002` (the reified-node carrier); this is
the repo's first ADR directory.

- **New reified class `spf:MilestoneContribution`** carrying a derived, milestone-scoped
  weight on the `(activity, milestone)` pair, with `spf:contributionFromActivity`
  (→ Activity), `spf:contributionToMilestone` (→ Milestone), and `spf:contributionWeight`
  (→ `xsd:integer`), all functional. The weight is `weight(A, M)` = how many of milestone
  `M`'s deliverables require activity `A`, derived purely from the already-owned edges
  `spf:deliverableMarksMilestone` and `spf:deliverableRequiresActivity`. It ranks
  importance **within** a milestone; it is not comparable across milestones.
- **No new source column.** The weight is **derived**, not a new fact; it is materialized
  at build time into `data/milestone-contributions.ttl` by
  `tools/build_milestone_contributions.py` (146 nodes, 8 milestones, 94 activities,
  weights 1–9). The `spf:milestone-all-milestones` aggregate is **excluded**, as milestone
  ordering (0.18.0) excluded it.
- **Recompute-and-diff gate.** The generator is byte-deterministic; the test suite
  rebuilds the file and diffs it, and independently recomputes every weight and compares,
  so a hand-edited or stale weight fails CI. This is how the materialized weight stays a
  pure function of the owned deliverable edges and cannot drift — the deliverable edges
  remain the sole owner.
- **Carrier = reified node**, not an edge annotation, because the weighted pairs do not
  coincide with the existing `spf:activityReachesMilestone` edges and a datatype property
  cannot carry a per-pair value. Later increments add sibling
  `spf:contributionFrom{Skill,Practice,Duty}` on the same node shape (Q4's second clause).
- `tools/build_milestone_contributions.py` fails closed before any write on: a missing
  input, a schema missing the class or any of the three properties with the required
  shape, a built graph with zero marks or zero requires edges (drained/drifted input), an
  edge whose target is not a typed individual, an ambiguous aggregate (more than one
  "All Milestones"), or an IRI collision.
- `tests/test_gates.py` section 16 (17 new cases: CONTROL weight correctness, aggregate
  exclusion, the recompute-and-diff + independent-recompute gate, and fail-closed killing
  tests for schema shape, referential integrity, drained input, ambiguous aggregate, and
  an IRI collision). `FLOOR` 392 → 409.
- Schema version 0.30.0 → 0.31.0. `docs/design/deep-reasoning-serving-layer.md` is brought
  under version control with ADR links.

## [0.30.0] — DRAFT (unreleased)

Stakeholder context links added — the serving layer's company-type axis continues.
Both links are OWNED on the stakeholder side (`stakeholders.csv` lists them on the
stakeholder row) and written once; every reverse is free via `owl:inverseOf`.

- **Deliverables** (`stakeholders."Deliverables"`, 7 edges) **reuse** the existing
  serves-family property `spf:deliverableServesStakeholder` (Deliverable → Stakeholder)
  rather than minting a new one: the source matrix's two Stakeholder↔Deliverable
  sentences ("stakeholders receive and judge the deliverables" / "deliverables are
  handed to stakeholders as the value of the work" — the latter is this property's
  verbatim definition) are the two directions of one relationship, which already has
  an owner. Stored in the property's declared direction (deliverable → stakeholder);
  the reverse `spf:servedBy` is not stored. **Single-source**: `deliverables.csv` has
  no stakeholder column, so there is nothing to mirror.
- **Workshops** (`stakeholders."Workshops"`, 57 edges) use a **new** property
  `spf:stakeholderParticipatesInWorkshop` (Stakeholder → Workshop), inverse
  `spf:workshopInvolvesStakeholder` (not stored) — a sibling to the existing
  `spf:participatesInWorkshop` (which is JobFunction-domain, so it does not fit). A
  second source copy, `workshops."Who Takes Part"`, **agrees exactly today** (57=57)
  and is used only as an exact **MIRROR gate**, never written.
- `tools/build_stakeholder_instances.py` extended to populate both links into
  `data/stakeholders.ttl` and to enforce, fail-closed before any write: schema-shape
  of both written properties, referential integrity (every named deliverable/workshop
  resolves to a built individual, read from `data/deliverables.ttl` / `data/workshops.ttl`
  via rdflib), the workshop mirror gate (both directions), and an unknown-stakeholder
  guard on "Who Takes Part". The source wraps comma-bearing list items in quotes, so
  the generator splits each list cell as one CSV record, not on bare commas.
- Schema: new `spf:stakeholderParticipatesInWorkshop` / `spf:workshopInvolvesStakeholder`
  pair; a note on `spf:deliverableServesStakeholder` that it is now populated from the
  stakeholder side; `STAKEHOLDER ATTRIBUTES` note updated (two links built, company-type
  link still deferred). `tests/test_gates.py` section 15 extended (schema-shape for both
  the reused and new properties, referential, both mirror directions, sibling-TTL
  failures, and the inner-CSV-split case); `FLOOR` raised.

## [0.29.0] — DRAFT (unreleased)

Company-type context links added — the first cross-class step of the deep-reasoning
serving layer's company-type axis. `company_type.csv` owns both links; each has a
second source copy that agrees exactly today and is used only to mirror-check.

- Two new object-property pairs in the schema:
  - `spf:companyTypeKeyDeliverable` (CompanyType → Deliverable), inverse
    `spf:deliverableKeyForCompanyType`. Populated from "Key Project Deliverables for
    This Environment" (7 edges). Reverse free via `owl:inverseOf`, not stored.
  - `spf:companyTypeWorksWithStakeholder` (CompanyType → Stakeholder), inverse
    `spf:stakeholderRelevantToCompanyType`. Populated from "Stakeholders" (16 edges).
    Reverse free via `owl:inverseOf`, not stored.
- `tools/build_companytype_instances.py` extended to populate both links into
  `data/company-types.ttl` and to enforce, fail-closed before any write: referential
  integrity (every named deliverable/stakeholder resolves to a built individual) and
  **two exact MIRROR gates** — the company-type side must equal `deliverables.csv`
  "Company Type" (7=7) and `stakeholders.csv` "Relevant Company Types" (16=16)
  respectively. A disagreement (the owned fact having two stories) stops the build.
  Both copies agree today, so a hard mirror is honest; this is the Deliverable →
  Milestone pattern, not the Activity → Milestone drift-allowlist (which is only for
  copies that cannot be reconciled).
- Schema: `COMPANY TYPE ATTRIBUTES` note updated (the two links are now built; the
  earlier note that the stakeholder copies "disagree" was wrong — they agree exactly).
  `tests/test_gates.py` section 10 extended (schema-shape, referential, and both
  mirror-gate killing tests); `FLOOR` raised.

## [0.28.0] — DRAFT (unreleased)

Stakeholder class instance data (A-Box) added — the first step toward the company-type
context layer (a stakeholder is a party the work serves or answers to).

- New `tools/build_stakeholder_instances.py` builds `data/stakeholders.ttl` from the
  framework source `stakeholders.csv`: 5 stakeholders (Client, End-user, Internal
  Teammate, Cross-functional Stakeholder, Customer), each with its own name
  (`rdfs:label`) only. `spf:Stakeholder` was already declared in the schema (it is the
  range of `spf:serves` / `spf:servedBy` and `spf:stakeholderBalancedAgainst`), so no
  new term is added.
- Label-only today: the source's `Stakeholder Description` column is blank for all 5
  rows, so no `rdfs:comment` is written. The generator reads that column, so a later
  upstream fill is captured on the next rebuild with no code change.
- This source has no `Data Type` column (unlike company-type and job-specialization),
  so file identity is guarded by requiring the stakeholder-specific `Stakeholder
  Description` column instead of a Data Type value.
- DEFERRED to later cross-class link passes: every cross-class link — relevant company
  types, deliverables, and workshops. The company-type ↔ stakeholder link has **two
  disagreeing source copies** (`stakeholders."Relevant Company Types"` vs
  `company_type."Stakeholders"`); that pass will pick one owner and drift-gate the
  other, exactly as activity ↔ milestone was settled in 0.27.0.
- Schema: added a `STAKEHOLDER ATTRIBUTES` note; updated the `COMPANY TYPE ATTRIBUTES`
  note (the Stakeholder class is now built). `tests/test_gates.py`: added a generator
  test section (fail-closed gates, label-only, no `rdfs:comment`).

## [0.27.0] — DRAFT (unreleased)

Activity ↔ Milestone drift reconciled upstream; the drift gate is now strict. No data
rows or schema terms changed — this is a build-integrity cleanup following the Baserow
reconciliation.

- The activity → milestone link (`spf:activityReachesMilestone`, added in 0.25.0) is
  owned by the activity's own `Milestones` column; the milestone side keeps a second
  manual copy (`Activities` in `milestones.csv`). In 0.25.0 the two disagreed on 5
  acknowledged edges, tolerated by an `ACCEPTED_DRIFT` allowlist.
- Those 5 edges were reconciled in Baserow on 2026-12-09 (the milestone side was
  conformed to the authoritative activity side): Implement +Rapid Ideation; Acceptance
  Testing and Continuous Discovery each −Card Sorting and −Prototype Concept Testing.
  Both columns now hold the same 142 edges.
- `tools/build_activity_instances.py`: the `ACCEPTED_DRIFT` allowlist (and its
  "reconciled upstream" warning branch) is **removed**. The drift gate now fails the
  build on **any** disagreement between `activity.Milestones` and `milestone.Activities`,
  so the two copies cannot silently diverge again.
- `data/activities.ttl` is unchanged (it was already built from the authoritative
  `activity.Milestones` column, 142 edges). `tests/test_gates.py` section 13 updated to
  match the stricter gate (the planted-drift killing test still fails closed).
- Note: this strict gate enforces two manual columns staying in exact sync, which is a
  single-source smell; the clean long-term fix is to derive `milestone.Activities` from
  `activity.Milestones` upstream and drop the manual copy.

## [0.26.0] — DRAFT (unreleased)

Job Specialization class instance data added — the 23 job specializations, each with
its own written facts. This completes the leaf class that other classes point to;
all of its cross-class links are deferred to later link passes.

- New data file `data/job-specializations.ttl`, generated by
  `tools/build_jobspecialization_instances.py` from the framework source
  `job_specializations.csv`. 23 `spf:JobSpecialization` individuals (classes-in-data
  22 → 23).
- Self-owned facts only: `rdfs:label` (the specialization name, every row),
  `rdfs:comment` (the "What Makes This Specialization Unique?" prose, present for 20 of
  23 — **optional**, emitted only when present), and the broad tech job category.
- One new schema term: `spf:specializationTechJobCategory` (an `owl:DatatypeProperty`,
  domain `spf:JobSpecialization`; predicates-in-data 82 → 83). It is **optional and
  multi-valued** — a source cell naming two categories ("Operations, Product Management")
  is split on the comma into two values; 3 rows carry none. Stored as a short literal
  tag, not structured individuals: the category vocabulary is not yet settled.
- Deferred, by decision, to later cross-class link passes: every cross-class link. The
  source carries roles/positions in three disagreeing columns ("Roles", "Roles 2",
  "Related Tech Fleet Positions"), the specialization tasks (Activity individuals), and
  the project types (ProjectType individuals). The schema already declares the
  specialization cross-class properties; they stay unpopulated until a later pass settles
  the role modeling.
- The architecture gate (`tools/check_ontology.py`) covers the class and property with no
  rule change (domain-checked; the datatype property carries literals). The generator
  fails closed on a missing input, an unparsable/mis-shaped schema, a header-only file, a
  missing column, a wrong "Data Type", a blank name, an empty or colliding slug, and an
  undecodable file. A blank description and a blank category are legitimate and not gated.
- `tests/test_gates.py`: added the generator's section (18 cases — 2 controls, 3 optional/
  multi-valued behaviour proofs, 13 killing tests); floor 319 → 337.

## [0.25.0] — DRAFT (unreleased)

Activity → Milestone cross-class link added — the project milestones each activity
reaches. First populated data for the already-declared `spf:activityReachesMilestone`
property.

- One owned link: `spf:activityReachesMilestone`, written into `data/activities.ttl`
  from the activity's own "Milestones" column (142 links across 85 of 100 activities; a
  blank cell is legitimate, so no non-empty requirement — only referential integrity).
  The property and its inverse `spf:milestoneReachedThrough` were already declared in the
  schema; no schema term is added. The reverse is never written — inverse-once, free via
  `owl:inverseOf`.
- Owner chosen deliberately, and a real upstream conflict surfaced. The same fact lives
  in two independent, hand-entered columns that have drifted: the activity's "Milestones"
  (142 edges) and the milestone's "Activities" (145 edges), disagreeing on 5 edges across
  3 activities. The data owner chose activity."Milestones" as authoritative (2026-12-08);
  the milestone side is to be reconciled in Baserow. The "UNIQUE …" columns are Baserow
  rollups of the owner (they cannot disagree), so they are not used as a check.
- **Drift gate, not a mirror gate.** Because the two manual columns genuinely disagree, a
  hard mirror would be impossible to pass honestly (and mirroring the rollup would be
  vacuous). Instead the build compares the owner against the milestone side's "Activities"
  column and fails closed on any disagreement outside an explicit `ACCEPTED_DRIFT` set of
  exactly those 5 acknowledged edges; it warns if a known edge is later reconciled
  upstream. New, unacknowledged drift cannot slip in silently.
- The architecture gate (`tools/check_ontology.py`) covers the link with no rule change:
  range-checked to `spf:Milestone`, domain-checked to `spf:Activity`, stored one direction
  only (the inverse `spf:milestoneReachedThrough` is confirmed not stored).
- `tests/test_gates.py` gains the activity generator's first dedicated test section: a
  control that the owned milestone link is emitted, plus a killing test for every new
  fail-closed check — an unknown milestone value, a milestones file that types no
  `spf:Milestone`, a new drift edge beyond `ACCEPTED_DRIFT`, and the two missing-input
  guards. The generator's older skill/practice referential checks remain a tracked
  (untested) backlog, exercised only via the control path.
- Still deferred (see the generated file's header): the remaining activity cross-class
  links — deliverable, tool, duty/RACI, job specialization, methodology, workshop.

## [0.24.0] — DRAFT (unreleased)

Deliverable → Milestone cross-class link added — the project milestone each
deliverable marks when it is delivered. First populated data for the already-declared
`spf:deliverableMarksMilestone` property.

- One owned link: `spf:deliverableMarksMilestone`, written into
  `data/deliverables.ttl` from the source's "Project Milestone Where It's Delivered"
  column (124 links across all 108 deliverables; every deliverable marks at least one
  milestone). The property and its inverse `spf:milestoneMarkedBy` were already declared
  in the schema (reaching/marking-a-milestone family); no schema term is added. The
  reverse is never written — inverse-once, free via `owl:inverseOf`.
- Single owner, chosen over the finer column. The source also has a "Project Milestones"
  column (MVP/MMP-phase granularity) whose values are mostly not Milestone individuals;
  "Project Milestone Where It's Delivered" is the column whose every value resolves to a
  built `spf:Milestone` (0 unresolved), so it is the sole owner. The 9 deliverables
  delivered across the whole project link the `spf:milestone-all-milestones` aggregate
  (itself a first-class Milestone), faithfully to the source rather than being expanded.
- **MILESTONE MIRROR gate.** The owned deliverable→milestone pairs must equal the
  milestone side's "All Deliverables In the Milestone" column exactly (124 = 124 today);
  a disagreement means the owned fact has two stories, so the build fails closed. This is
  the same mirror discipline as the existing deliverable→activity link.
- The architecture gate (`tools/check_ontology.py`) covers the link with no rule change:
  range-checked to `spf:Milestone`, domain-checked to `spf:Deliverable`, stored one
  direction only (the inverse `spf:milestoneMarkedBy` is confirmed not stored).
- `tests/test_gates.py` now runs 311 cases, 9 new for this link: a control that the
  owned milestone link is emitted, plus a killing test for every new fail-closed check —
  an unknown milestone value, an empty milestone cell, both directions of a MILESTONE
  MIRROR disagreement, a milestones file that types no `spf:Milestone`, and the two
  missing-input guards. This is the deliverable generator's first dedicated test section;
  its older activity-mirror and derivation gates remain a tracked (untested) backlog,
  exercised only via the control path.
- Still deferred (see the generated file's header): the remaining deliverable
  cross-class links — workshop, owning duty, company/project type, and the hand-off
  story arc — to be wired from those classes.

## [0.23.0] — DRAFT (unreleased)

Methodology → Job Function cross-class link added — the job functions that use each
methodology. Builds on the 0.22.0 Methodology → Activity link in the same file.

- One owned link: `spf:methodologyUsedByJobFunction`, written into
  `data/methodologies.ttl` from the source's "Job Roles that Use the Method" column
  (44 links across the 6 methodologies). Two new terms: that property
  (`owl:ObjectProperty`, `rdfs:domain spf:Methodology`, `rdfs:range spf:JobFunction`)
  and its inverse `spf:jobFunctionUsesMethodology` (reverse never written — inverse-once).
- **Curated discipline → JobFunction map.** The source names broad disciplines ("UX
  Design", "Product Ownership", "Development") that do not string-match the JobFunction
  labels, so a 9-entry map in the generator is the one owner of that correspondence;
  each target is validated to be a built `spf:JobFunction`.
- **Two roles left unlinked, by decision.** "Solutions Architecture" and "Scrum Master"
  have no JobFunction (nor JobSpecialization) individual — the Scrum row lists "Scrum
  Master" and "Agile Coaching" as separate roles, so they are distinct and not folded
  together — so they are explicitly known-unmapped and flagged for a later pass. The
  generator fails closed on any *other* unrecognised role, and on a known-unmapped role
  that no longer appears in the source (a stale allowlist).
- Single source: `job_functions.csv` carries no reverse methodology column, so there is
  no mirror to cross-check; the generator fails closed on an unrecognised role instead.
- The architecture gate (`tools/check_ontology.py`) covers the link with no rule
  change: range-checked to `spf:JobFunction`, domain-checked to `spf:Methodology`,
  stored one direction only (inverse pairs 38 → 39; spf predicates in data 79 → 80).
- `tests/test_gates.py` now runs 302 cases, 15 new for this link (controls that the
  mapped link is emitted and the known-unmapped roles are *not* linked, plus a killing
  test for every new fail-closed check — missing/empty job-functions file, a map target
  that is not a built JobFunction, blank/duplicate/unrecognised role, stale allowlist,
  a corpus floor that at least one method resolves a job function, and the four
  schema-shape guards).
- Still deferred (see the schema's METHODOLOGY ATTRIBUTES note): the generic per-role
  task columns (a future role→activity pass), "Other agile methods" (a complete graph —
  no signal), and the splash image.

## [0.22.0] — DRAFT (unreleased)

Methodology → Activity cross-class link added. This is the first pass that wires a
cross-class link onto an already-built class rather than adding a new class: each
methodology now records the activities it involves.

- One owned link per methodology: `spf:methodologyRequiresActivity`, written into
  `data/methodologies.ttl` from the source's "All Tasks Involving the Methodology"
  column (173 links across the 6 methodologies). Every entry resolves to an existing
  `spf:Activity` individual in `data/activities.ttl`.
- Two new terms: `spf:methodologyRequiresActivity` (`owl:ObjectProperty`,
  `rdfs:domain spf:Methodology`, `rdfs:range spf:Activity`) and its inverse
  `spf:activityInvolvedInMethodology`. The reverse direction is never written — it is
  free via `owl:inverseOf` (inverse-once).
- Single source: "All Tasks" is the sole owner of this link. The four per-role task
  columns (UX Research / UX Design / Product Owner / Agile Coach) were measured to be
  byte-identical from row to row — a generic role→task table duplicated onto every
  methodology — so they carry no per-methodology signal and are not used, and they are
  not a valid cross-check of "All Tasks". With no mirror column, the link is
  single-source and the generator fails closed on a task that does not resolve.
- `tools/build_methodology_instances.py` now loads the built activities, resolves each
  task, and fails closed (in addition to its existing checks) on a missing activities
  file, an activities file with no `spf:Activity`, a blank "All Tasks" cell, a task
  that resolves to no Activity, a task listed twice in one cell, and a schema whose
  `spf:methodologyRequiresActivity` is not an object property with domain Methodology,
  range Activity, and the declared inverse.
- The architecture gate (`tools/check_ontology.py`) covers the new link with no rule
  change: it is range-checked to `spf:Activity`, domain-checked to `spf:Methodology`,
  and confirmed stored in one direction only (inverse pairs 37 → 38; spf predicates in
  data 78 → 79).
- `tests/test_gates.py` now runs 287 cases, 11 new for this link (a control asserting
  the link is emitted, plus a killing test for every new fail-closed check).
- Still deferred (see the schema's METHODOLOGY ATTRIBUTES note): the job roles that use
  a methodology (→ `spf:JobFunction`), the generic per-role task columns (a future
  role→activity pass), "Other agile methods" (a complete graph in the source, no signal
  to store), and the splash image (presentation metadata).

## [0.21.0] — DRAFT (unreleased)

Job Industry-class instance data (A-Box) added, in `data/job-industries.ttl`. This
pass models each job industry's OWN written facts only.

- The 29 job industries as named individuals that reference the schema. Each carries
  its name (`rdfs:label`) and its common job titles
  (`spf:industryCommonJobTitles`), a prose list whose source line breaks are kept.
- One new term: `spf:industryCommonJobTitles`, an `owl:DatatypeProperty` with
  `rdfs:domain spf:JobIndustry`. The class `spf:JobIndustry` was already declared.
- Single source: nothing here is derived or mirrored; every triple is the job
  industry's own fact, written once.
- Generated by `tools/build_jobindustry_instances.py`, fail-closed on a missing
  input, an unparsable schema or one missing the class or the written property with
  the shape this generator depends on, a header-only file, a missing column, a row
  whose "Data Type" is not "Job Industry", a row with data but a blank name, a name
  that slugs to empty, two names that collide to one slug, and a blank written field.
- The architecture gate (`tools/check_ontology.py`) covers the new individuals and
  the new predicate (classes in data 21 → 22; spf predicates in data 77 → 78, all
  declared).
- `tests/test_gates.py` now runs 276 cases, 16 of them for the job-industry
  generator (two positive controls, plus a killing test for every fail-closed check).
- Deferred, by decision (see the schema's JOB INDUSTRY ATTRIBUTES note): every
  cross-class link — the transferable technical and interpersonal skills coming from
  the industry (Skill individuals) and the weak "industry shapes which X matters"
  family. The "Transitioning into ..." columns carry only the industry's own name, so
  they hold no signal and are not modeled.

## [0.20.0] — DRAFT (unreleased)

Company Type-class instance data (A-Box) added, in `data/company-types.ttl`. This
pass models each company type's OWN written facts only.

- The 4 company types (In-house Company, Agency, Freelance and Consulting, Startup)
  as named individuals that reference the schema. Each carries its name
  (`rdfs:label`).
- No per-instance description: the source's "Work Type Description" column is empty
  for every row, so no `rdfs:comment` is written. The class-level definition of
  `spf:CompanyType` already lives in the schema, so the name is the only self-owned
  fact. (If that column is filled upstream later, add `rdfs:comment`.)
- No new term: `spf:CompanyType` was already declared, and the name is an rdfs
  built-in.
- Single source: nothing here is derived or mirrored; every triple is the company
  type's own fact, written once.
- Generated by `tools/build_companytype_instances.py`, fail-closed on a missing
  input, an unparsable schema or one missing the class, a header-only file, a
  missing column, a row whose "Data Type" is not "Company Type", a row with data but
  a blank name, a name that slugs to empty, and two names that collide to one slug.
- The architecture gate (`tools/check_ontology.py`) covers the new individuals with
  no rule change (classes in data 20 → 21; no new predicate).
- `tests/test_gates.py` now runs 260 cases, 14 of them for the company-type
  generator (two positive controls, a positive assertion that no description is
  emitted, plus a killing test for every fail-closed check).
- Deferred, by decision (see the schema's COMPANY TYPE ATTRIBUTES note): every
  cross-class link — the key project deliverables for the environment and the
  stakeholders a company type works with. The Stakeholder class is not built yet.

## [0.19.0] — DRAFT (unreleased)

Project Type-class instance data (A-Box) added, in `data/project-types.ttl`. This
pass models each project type's OWN written facts only.

- The 5 project types (Website Project, Web Application Project, Mobile App
  Project, Service Design Project, Discovery Project) as named individuals that
  reference the schema. Each carries its name (`rdfs:label`) and its description
  (`rdfs:comment`, from "Project Type Description").
- No new term: `spf:ProjectType` was already declared, and the facts are rdfs
  built-ins (`rdfs:label`, `rdfs:comment`).
- PENDING, not invented: the class-level definition of `spf:ProjectType`. The
  data-types matrix leaves "Project Type" without a description upstream, so the
  class keeps only its label and a definition waits for the maintainer's wording.
- Source note: the export's "Data Types" column labels only the first row and is
  blank on the rest (a grouping artifact). The generator accepts a blank there but
  fails closed on any other type and if no row carries "Project Type" at all.
- Single source: nothing here is derived or mirrored; every triple is the project
  type's own fact, written once.
- Generated by `tools/build_projecttype_instances.py`, fail-closed on a missing
  input, an unparsable schema or one missing the class, a header-only file, a
  missing column, a row whose "Data Types" is a type other than "Project Type", no
  row carrying "Project Type" at all, a row with data but a blank name, a name that
  slugs to empty, two names that collide to one slug, and a blank description.
- The architecture gate (`tools/check_ontology.py`) covers the new individuals with
  no rule change (classes in data 19 → 20; no new predicate).
- `tests/test_gates.py` now runs 246 cases, 15 of them for the project-type
  generator (two positive controls — valid build and the blank-"Data Types" export
  quirk accepted — plus a killing test for every fail-closed check).
- Deferred, by decision (see the schema's PROJECT TYPE ATTRIBUTES note): every
  cross-class link — the key specializations and functions involved, the
  per-discipline deliverables a project type produces, and the product milestones
  it comprises. Several of those target classes are not built yet.

## [0.18.0] — DRAFT (unreleased)

Milestone ordering modeled, in `data/milestones.ttl`. The eight sequenced
milestones are linked by `spf:milestonePrecedesMilestone`, one edge per adjacent
pair: Intake → Continuous Discovery → Vision → Scope → Requirements → Implement →
Acceptance Testing → Launch.

- Derive, don't store: `spf:precedes` is transitive with a clean inverse
  (`spf:follows`), so every non-adjacent pair and the reverse direction are
  derived by the reasoner. Only the seven immediate edges are stored, and only the
  `precedes` direction (inverse once). The "All Milestones" aggregate (order 0)
  sits outside the sequence and gets no edge.
- One owner for the order: the generator reads the rank from the source's
  "Milestone Order" column and cross-checks "Should Be Done Before"/"Should Be
  Done After" against it, failing closed on any disagreement, so an inconsistent
  re-export cannot silently produce a wrong order.
- `spf:milestonePrecedesMilestone` already existed in the schema (declared in
  0.17.0); this pass activates it. No new term, no gate rule change.
- Source-data fix (upstream, in step with this pass): "Milestone Order" had a tie
  (Scope and Vision both rank 3) and a gap, and "Should Be Done Before" named the
  wrong successor in two rows; these were corrected so all three ordering columns
  agree. The "Should Be Done After" column — the only internally complete and
  consistent ordering signal in the source — places Vision before Scope, which the
  chain follows. The same correction is still owed to the upstream Baserow source.
- `tests/test_gates.py` now runs 231 cases, 13 of them new for the milestone
  ordering (a positive control that the edge is emitted, plus a killing test for
  every ordering gate and schema-shape check).

## [0.17.0] — DRAFT (unreleased)

Milestone-class instance data (A-Box) added, in `data/milestones.ttl`. This pass
models each milestone's OWN written facts only.

- The 9 milestones (Intake, Scope, Vision, Requirements, Implement, Acceptance
  Testing, Launch, Continuous Discovery, and an "All Milestones" aggregate the
  source also types as a Milestone) as named individuals that reference the
  schema. Each carries its name (`rdfs:label`) and its description
  (`rdfs:comment`, from "Milestone Description").
- Two written fields, always present in the source: `spf:milestoneImportance`
  ("Why Is This Milestone Important?") and `spf:milestoneWhenToDo` ("When Should
  You Do This Milestone In Projects?").
- The learn-more link ("Where Can I Learn More?") is `rdfs:seeAlso`; the URL is
  labelled once with the text before it, the same way the sibling classes
  (Activity, Deliverable, Duty, Practice) handle their learn-more column. All 9
  share one resource, so the graph has one labelled URL.
- Single source: nothing here is derived or mirrored; every triple is the
  milestone's own fact, written once.
- Schema (0.17.0): the `spf:Milestone` class already existed (with a source
  definition); this pass adds the two `owl:DatatypeProperty` above, each with
  `rdfs:domain spf:Milestone`.
- Generated by `tools/build_milestone_instances.py`, fail-closed on a missing
  input, an unparsable schema or one missing the class or a written property, a
  header-only file, a missing column, a row whose "Data Type" is not "Milestone",
  a row with data but a blank name, a name that slugs to empty, two names that
  collide to one slug, a blank written field, a learn-more cell with no URL, and
  one URL labelled two ways.
- The architecture gate (`tools/check_ontology.py`) covers the new terms with no
  rule change.
- `tests/test_gates.py` now runs 218 cases, 17 of them for the milestone
  generator (a control plus a killing test for every fail-closed check).
- Deferred to a later pass, by decision (see the schema's MILESTONE ATTRIBUTES
  note): the ordering — "Milestone Order" has ties (two milestones share rank 3)
  and a 0 for the "All Milestones" aggregate, and "Should Be Done Before"/"Should
  Be Done After" are NOT inverse-consistent (three pairs disagree), so storing
  them as `spf:milestonePrecedesMilestone` (declared transitive with a clean
  inverse) would assert an order the data does not hold. Also deferred: every
  cross-class link (the deliverables, skills, practices, and activities in a
  milestone — all resolve to existing individuals, and the skill/activity lists
  look like roll-ups; the RACI roles, named two ways as job functions AND team
  functions; and the projects, project phases, project types, and workshops a
  milestone appears in). Several target classes are not built yet (Project,
  ProjectType, Project Phase, Team Function). The splash image is presentation
  metadata, not stored; the "affects other milestones" column is empty upstream.
- Verified with rdflib: schema 959 triples; schema plus all instance files 15,513;
  `milestones.ttl` 55 (9 milestones × 6 + 1 labelled URL); the architecture gate
  passes with 19 classes and 76 predicates all declared, 3 functional properties,
  and zero stored triples for any derived property; the new file has zero
  replacement characters.

## [0.16.0] — DRAFT (unreleased)

Methodology-class instance data (A-Box) added, in `data/methodologies.ttl`. This
pass models each methodology's OWN written facts only.

- The 6 agile methodologies (Google Design Sprint, Scrum, Kanban, Continuous
  Discovery, Lean UX, Scaled Agile Framework) as named individuals that reference
  the schema. Each carries its name (`rdfs:label`, from "Agile Method Name").
- Five written fields, always present in the source, kept as the source wrote
  them: `spf:methodologyWhenUsed` ("When Is This Method Used?"),
  `spf:methodologyCreatedBy` ("Who Created This Method?", a free-text note, not a
  link to a person), `spf:methodologyComparison` ("How Does This Method Compare to
  … Other Agile Methods?"), `spf:methodologyWorkEnvironments` ("…What Kinds of Work
  Environments Is It Best to Use This Method?"), and `spf:methodologySteps` ("Steps
  to Perform the Method", a prose summary — not the structured workshop-step
  individuals).
- The learn-more link ("Resource to Learn More") is `rdfs:seeAlso`, the same place
  the Workshop class keeps its learn-more link.
- Single source: nothing here is derived or mirrored; every triple is the
  methodology's own fact, written once.
- Schema (0.16.0): the `spf:Methodology` class already existed (with a source
  definition); this pass adds the five `owl:DatatypeProperty` above, each with
  `rdfs:domain spf:Methodology`.
- Generated by `tools/build_methodology_instances.py`, fail-closed on a missing
  input, an unparsable schema or one missing the class or a written property, a
  header-only file, a missing column, a row whose "Data Type" is not
  "Methodology", a row with data but a blank name, a name that slugs to empty, two
  names that collide to one slug, a blank written field, and a malformed
  learn-more URL.
- The architecture gate (`tools/check_ontology.py`) covers the new terms with no
  rule change.
- `tests/test_gates.py` now runs 201 cases, 17 of them for the methodology
  generator (a control plus a killing test for every fail-closed check).
- Deferred to a later pass, by decision (see the schema's METHODOLOGY ATTRIBUTES
  note): the tasks a methodology involves (its source task columns resolve to
  existing `spf:Activity` individuals) and the job roles that use it (they resolve
  to existing `spf:JobFunction` individuals). These are cross-class links other
  classes already own, and the source carries them per role plus an "all tasks"
  roll-up that is NOT the union of the per-role lists, so the intended shape is a
  modeling decision left for the maintainer. "Other agile methods"
  (`spf:methodologyBlendsWith` exists for it) is a complete graph in the source —
  every method lists every other — so it carries no signal to store yet. The
  splash image is presentation metadata the ontology models nowhere else; not
  stored.
- Verified with rdflib: schema 951 triples; schema plus all instance files 15,451;
  `methodologies.ttl` 48 (6 methodologies × 8); the architecture gate passes with
  18 classes and 74 predicates all declared, 3 functional properties, and zero
  stored triples for any derived property; the new file has zero replacement
  characters.

## [0.15.0] — DRAFT (unreleased)

Workshop Step-class instance data (A-Box) added, in `data/workshop-steps.ttl`.
Builds on 0.13.0 (the Workshop class); same shape as Workshop Template Sections.

- The 183 workshop steps as named individuals that reference the schema. Each
  carries its title (`rdfs:label`, from "Step Title").
- One owned link per step: the one workshop whose run the step belongs to (new
  `spf:stepOfWorkshop`, declared `owl:FunctionalProperty`, inverse
  `spf:workshopHasStep`, 183 links). The workshop side is the free
  `owl:inverseOf` and is not stored.
- Order has one owner: a step's one-based position in its workshop's run (new
  `spf:stepOrder`, `xsd:integer`, 183 values).
- Six written fields kept as the source wrote them. Three are always present:
  `spf:stepDoThisNow` ("Do This Now"), `spf:stepDoneWhen` ("Done When"),
  `spf:stepTimeBox` ("Time Box", free text such as "~10 min" or "varies", 549 in
  all). Three are optional, written only where the source has them:
  `spf:stepPrompts` ("Prompts / Questions"), `spf:stepOutput` ("Output of This
  Step"), `spf:stepTipsAndPitfalls` ("Tips & Pitfalls", 501 present; 16 steps
  leave all three blank).
- Single source: the Workshop is the EXISTING object, so it owns which steps it
  has and in what order, in its own ordered id-list in `workshops.csv` ("Workshop
  Steps"). The generator reads membership and order FROM that list; the step
  file's own "Workshop" and "Order" columns are non-authoritative mirrors proven
  to agree exactly before writing. 34 of the 35 workshops have steps (Team Agile
  Workshops Template has none).
- Schema (0.15.0): `spf:WorkshopStep` gains a structural definition (the source
  gives no class-level description, so this describes the role the data shows,
  not invented intent — flagged for the maintainer), plus the eight properties
  above.
- Generated by `tools/build_workshop_step_instances.py`, fail-closed on the same
  checks as the section generator, plus a blank required field (title, do this
  now, done when, time box).
- The architecture gate (`tools/check_ontology.py`) covers the new terms with no
  rule change.
- `tests/test_gates.py` now runs 184 cases, 38 of them for the step generator
  (a killing test for every fail-closed check, and a control proving optional
  fields may be blank). This pass also backfilled four guard tests into the
  sibling section generator's cases (blank key column, undecodable file, empty
  slug, unparsable workshops.ttl), bringing it to the same bar.
- Not modeled this pass: any link between steps and template sections (the source
  gives none), and per-step links to tools or deliverables (no column).
- Verified with rdflib: schema 931 triples; schema plus all instance files
  15,383; `workshop-steps.ttl` 1,782 (183 steps × 7 base + 501 optional); the
  architecture gate passes with 3 functional properties and zero stored triples
  for any derived property; the new file has zero replacement characters.

## [0.14.0] — DRAFT (unreleased)

Workshop Template Section-class instance data (A-Box) added, in
`data/workshop-template-sections.ttl`. Builds on 0.13.0 (the Workshop class).

- The 191 workshop template sections as named individuals that reference the
  schema. Each carries its name (`rdfs:label`, from "Section / Prompt") and a
  note on what goes there (`rdfs:comment`, from "What Goes Here").
- One owned link, written once per section: the one workshop whose template the
  section belongs to (new `spf:sectionOfWorkshop`, declared
  `owl:FunctionalProperty`, inverse `spf:workshopHasTemplateSection`, 191 links).
  The workshop side is the free `owl:inverseOf` and is not stored.
- Order has one owner: a section's one-based position in its workshop's template
  (new `spf:sectionOrder`, `xsd:integer`, 191 values). The workshop-to-section
  set is unordered and recovered by sorting on this.
- Single source: the Workshop is the EXISTING object, so it owns which sections
  it has and in what order, in its own ordered id-list in `workshops.csv`. The
  generator reads membership and order FROM that list. The section file's own
  "Workshop" and "Order" columns are non-authoritative mirrors; the generator
  proves both agree exactly, and proves the stored order rebuilds each workshop's
  source list, before writing. 34 of the 35 workshops have sections (Team Agile
  Workshops Template has none).
- Schema (0.14.0): `spf:WorkshopTemplateSection` gains a structural definition
  (the source gives no class-level description, so this describes the role the
  data shows, not invented intent — flagged for the maintainer), plus the three
  properties above.
- Generated by `tools/build_workshop_section_instances.py`, which fails closed
  on: missing input; a header-only file; a missing column; a blank label,
  comment, or mirror cell; a non-integer or duplicate id; an id-mirror
  disagreement; a workshop list with non-id text; an id listed by two workshops;
  a section no workshop lists (or an id no section provides); a workshop with
  sections but no built individual; two workshop rows that merge to one name or
  collide to one slug (which would silently drop sections); and a membership or
  order mirror that disagrees.
- The architecture gate (`tools/check_ontology.py`) covers the new terms with no
  rule change: `spf:sectionOfWorkshop` is checked functional (rule 6) and
  domain/range-well-formed (rule 4), and inverse-once (rule 2) keeps
  `spf:workshopHasTemplateSection` unstored.
- `tests/test_gates.py` now runs 142 cases, 32 of them for the section generator
  (a killing test for every fail-closed check, including each schema-shape guard).
- Not modeled this pass: the workshop step list (its own class, built next) and
  per-section links to tools or deliverables, which have no column in the source.
- Verified with rdflib: schema 892 triples; schema plus all instance files
  13,562; `workshop-template-sections.ttl` 955 triples (191 sections × 5); the
  architecture gate passes with 2 functional properties and zero stored triples
  for any derived property; the new file has zero replacement characters.

## [0.13.0] — DRAFT (unreleased)

Workshop-class instance data (A-Box) added, in `data/workshops.ttl`.

- The 35 workshops as named individuals that reference the schema. Each carries a
  summary (`rdfs:comment`) and up to sixteen more written fields kept as the
  source wrote them (line breaks included; line endings and trailing spaces
  normalised, no visible text changed): pitch, goals, value, prerequisites,
  core questions, steps to complete, expected outcomes, what done well looks
  like, time needed, frequency, ownership, pitfalls and tips, where to keep the
  output, additional details, brief, and the raw FigJam board text (582 written
  fields in all). The raw board text is unedited and makes up most of the file's
  1.1 MB; it was included at the maintainer's direction.
- Three owned links, written once from the workshop side: the practices a
  workshop teaches (new `spf:workshopTeachesPractice`, inverse
  `spf:practiceTaughtInWorkshop`, 117 links), the one duty that runs it (new
  `spf:workshopRunByDuty`, inverse `spf:dutyRunsWorkshop`, declared
  `owl:FunctionalProperty` and enforced by both the generator and the gate,
  35 links), and the
  deliverables it produces (`spf:workshopProducesDeliverable`, already in the
  schema, 73 links; five workshops produce none). Each has a mirror column on the
  other class's source file, and the generator requires the two sides to agree
  exactly (117, 35, and 73 pairs) before writing.
- Three fixed-choice facts point at controlled values the schema defines once:
  whether a trainer facilitates the workshop (`spf:workshopTrainerFacilitation`,
  three values), when it happens in a project (`spf:workshopTiming`, three
  values), and its typical week (`spf:workshopTypicalWeek`, six values). The
  generator finds each value by its label in the schema, so a value the schema
  does not define stops the build.
- Single source by derivation, not storage: two source columns are exact rollups,
  so they are NOT stored. `spf:workshopInvolvesActivity` (142 links) is derived as
  `workshopProducesDeliverable o deliverableRequiresActivity`, and
  `spf:workshopAppliesSkill` (824 links) as `workshopProducesDeliverable o
  deliverableRequiresActivity o activityRequiresSkill`. The generator reads both
  chains from the schema and proves each reproduces its source column ("Related
  Activities", "Related Workshop Skills") for all 35 workshops.
  `spf:workshopAppliesSkill` is declared the inverse of the existing
  `spf:skillAppliedInWorkshop`.
- Three links out per workshop: its public template (`spf:workshopTemplateLink`,
  35), a filled-in example (`spf:workshopExampleLink`, 33), and a learn-more
  source (`rdfs:seeAlso`, 33).
- Generated by `tools/build_workshop_instances.py`, which fails closed on seven
  checks: source shape; no emptied cell (22 cells that are blank in the source
  today are named in an allow-list that can only shrink); referential integrity,
  with exactly one duty per workshop; controlled values; mirror agreement;
  derivation faithfulness; and well-formed links.
- `tests/test_gates.py` now runs 110 cases, 37 of them for the workshop generator.
- Not modeled this pass: the milestone a workshop belongs to (waits for the
  Milestones class; the milestone side already agrees on all 36 pairs), who takes
  part (waits for a Stakeholders class), the workshop step and template section
  lists (their own classes, built next), and links to tools, job functions, and
  other workshops, which have no column in workshops.csv.
- Verified with rdflib: schema 877 triples; schema plus all instance files 12,592;
  `workshops.ttl` 1,083 triples; the architecture gate passes with 16 chains and
  zero stored triples for any derived property; `workshops.ttl` has zero
  replacement characters.

## [0.12.0] — DRAFT (unreleased)

Job Function-class instance data (A-Box) added, in `data/job-functions.ttl`.

- The 11 job functions as named individuals that reference the schema. Each
  carries a plain-language description (`rdfs:comment`), a verbatim "you may like
  this job function if" explainer (`spf:jobFunctionEnjoyIf`), and the other job
  titles it goes by (`spf:jobFunctionAlternateTitle`, 47 in all).
- Two owned links, written once from the job-function side: the duties it is made
  up of (`spf:jobFunctionComprisesDuty`, already in the schema, from "Associated
  Duties", 37 links) and the activities it requires (new
  `spf:jobFunctionRequiresActivity`, inverse `spf:activityRequiredByJobFunction`,
  from "Required Activities", 242 links). The required activities are a
  hand-picked list, not a rollup of the duties' activities (equal for only 3 of
  the 11), so they are stored.
- Single source by derivation, not storage: four source columns are exact rollups
  of facts owned elsewhere, so they are NOT stored. Each is DERIVED with
  `owl:propertyChainAxiom`:
  `jobFunctionRequiresSkill <= jobFunctionComprisesDuty o dutyCoreSkill` (600),
  `jobFunctionFoundationalSkill <= jobFunctionComprisesDuty o dutyFoundationalSkill`
  (249, a new property with inverse `spf:foundationalSkillOfJobFunction`),
  `jobFunctionProducesDeliverable <= jobFunctionComprisesDuty o
  dutyResponsibleForDeliverable` (259), and
  `jobFunctionInvolvesPractice <= jobFunctionRequiresActivity o
  activityInvolvesPractice` (76, a new property with inverse
  `spf:practiceInvolvedInJobFunction`). The source "Skills Required for the Role"
  and "Foundational Skills" columns turned out to be the duties' own two skill
  lists added together across the job function's duties, which is why those lists
  are now owned on Duty (see 0.11.0) and only derived here.
- Generated by `tools/build_jobfunction_instances.py`, which fails closed on five
  checks: required prose and at least one alternate title; source shape (every
  consumed column present in the header, no row with data and a blank name, no
  empty or repeated slug); referential integrity (every duty and activity
  resolves, an unresolvable value stops the build); at least one duty and one
  required activity per job function; and derivation faithfulness, which proves
  for all 11 job functions that each of the four property chains reproduces its
  stored source column exactly before that column is dropped, and names the
  differing values if it does not. The generator reads each chain from the
  schema's own `owl:propertyChainAxiom` rather than keeping a private copy, so a
  chain that is removed, repointed, or duplicated in the schema stops the build.
- The duty generator now stops on any emptied link cell, so a blanked cell cannot
  silently drop one of a duty's lists. A cell that only lost some of its values is
  not detected. The only cells allowed to be empty are the three the "everyone"
  duty leaves blank in the source, named in an allow-list that itself fails the
  build once an entry is no longer needed. The generator also reads the
  `spf:dutyRequiresSkill` chains from the schema instead of naming the three RACI
  columns itself. `data/duties.ttl` is unchanged by this.
- New architecture gate, `tools/check_ontology.py`, which
  `.github/workflows/checks.yml` is set up to run on every pull request. It reads
  its rules from the schema and fails if a property derived by property chain, its
  inverse, or a property it is a sub-property of has a stored triple; if both
  directions of an inverse pair are stored; if the data uses an `spf:` predicate
  or class the schema does not declare; if a link points at an individual nothing
  types; if a property that is not a datatype property holds a literal; if a
  subject or `spf:` target has the wrong class for a domain or range the schema declares
  on the property or on one it is a sub-property of; if the schema points at an
  individual nothing defines; or if any chain derives nothing. The last two are
  what a missing data file or a namespace mismatch looks like. It needs only this repository,
  not the framework source files.
- New `tests/test_gates.py`, also run in CI: 72 cases that run the real gate and
  the duty and job-function generators against a planted violation each and
  require exit 1, the right message, and no output file, plus valid controls
  that must pass.
- Definitions tightened so the three duty and job-function skill properties
  cannot be confused: `spf:dutyCoreSkill` says it is not the derived
  `spf:dutyRequiresSkill` nor a subset of it, `spf:dutyRequiresSkill` points to
  the hand-picked list, and `spf:jobFunctionRequiresSkill` says it rolls up the
  core list. `spf:jobFunctionRequiresActivity` no longer says "responsible for",
  which read as the RACI role.
- `job_functions.csv` has no per-instance learn-more column, so no `rdfs:seeAlso`
  is emitted for this class.
- Not modeled this pass: the "Skills" column (a third, different skill list whose
  meaning is not yet settled), the "Deliverables" column (one value, on one job
  function, already inside its derived deliverables), "Practices 2" (identical to
  "Practices"), and the links that wait for their classes (tools,
  specializations, project types, milestones, workshops, methodologies, company
  types, job industries) or have no source column (peer job functions).
- Verified with rdflib: schema 714 triples; schema plus all instance files 11,346;
  all 11 job functions typed with prose, titles, and both owned links; 279 distinct
  owned links, all resolving; zero stored triples for any of the four derived
  properties; the four chains declared and materializing 600, 249, 259, and 76
  links from the built files; no inverse pair stored in both directions, and no
  inverse of a derived property stored at all;
  `job-functions.ttl` has zero replacement characters.

## [0.11.0] — DRAFT (unreleased)

Duty-class instance data (A-Box) added, in `data/duties.ttl`.

- The 18 duties as named individuals that reference the schema. Each carries a
  plain-language description (`rdfs:comment`), three verbatim explainer prose
  fields (what it takes to succeed, why it matters, who might enjoy it), a
  learn-more source, and its RACI assignment of activities.
- RACI modeling: a duty's "Responsible" activities reuse the existing
  `spf:dutyComprisesActivity` (a duty is made up of the activities it is
  responsible for) rather than a parallel "responsible" property. "Accountable",
  "Consulted", and "Informed" get three new object properties
  (`spf:dutyAccountableForActivity`, `spf:dutyConsultedOnActivity`,
  `spf:dutyInformedOfActivity`), each with its inverse. The deliverables a duty is
  responsible for are a fifth owned link (`spf:dutyResponsibleForDeliverable`).
- Single source by derivation, not storage: a duty's required skills and involved
  practices are NOT stored. They are DERIVED with `owl:propertyChainAxiom` as the
  union over the activities the duty is Responsible, Accountable, or Consulted for
  (not Informed, which is near-constant and carries no signal):
  `dutyRequiresSkill <= {dutyComprisesActivity | dutyAccountableForActivity |
  dutyConsultedOnActivity} o activityRequiresSkill`, and the same three roles
  composed with `activityInvolvesPractice` for `dutyInvolvesPractice`. OWL 2 reads
  the three `owl:propertyChainAxiom` on one property as a union of the chains. The
  duty's own "Practices" column is superseded by this derivation, at the
  maintainer's direction, so it is not emitted (the same derive-don't-store pattern
  used in 0.3.0 and 0.10.0). Including Consulted is deliberate and makes the
  derived skill set broad for several duties; that breadth is intended and is
  recorded on the property definition.
- Two hand-picked skill lists are stored on the duty, their single owner:
  `spf:dutyCoreSkill` from "Skills Required For the Duty" (617 links) and
  `spf:dutyFoundationalSkill` from "Foundational Skills" (221 links), each with its
  inverse. They are a different fact from the derived `spf:dutyRequiresSkill`:
  shorter, and with a few skills the derivation does not reach. One duty
  ("everyone") lists none. A job function's skill lists are exact rollups of these
  two columns across its duties, so they are derived from here in 0.12.0 rather
  than stored a second time.
- Inverse-once: each of the seven owned links is written once from the duty side;
  its inverse (`spf:partOf` for the Responsible activities, which reuse the
  composition family, and `spf:activityAccountableToDuty`, `spf:activityConsultsDuty`,
  `spf:activityInformsDuty`, `spf:deliverableResponsibilityOfDuty`,
  `spf:coreSkillOfDuty`, `spf:foundationalSkillOfDuty`) is free via
  `owl:inverseOf` and is never asserted in the data. 3,723 distinct owned links
  (2,885 activity and deliverable links plus 838 skill-list links).
- Three datatype properties carry the explainer prose: `spf:dutySuccessFactors`,
  `spf:dutyImportance`, and `spf:dutyEnjoyIf`.
- Generated by `tools/build_duty_instances.py`, which fails closed on seven checks:
  every prose field non-empty; a learn-more URL present; slug uniqueness;
  referential integrity (every RACI activity resolves to an Activity individual,
  every responsible deliverable to a Deliverable, and every listed skill to a
  Skill — an unresolvable value stops the build, it is never silently dropped);
  every duty comprises at least one Responsible activity; non-vacuous derivation
  (every duty derives at least one skill through the property chain); and source
  shape (every consumed column present in the header, no row with data and a blank
  name, no two rows sharing a slug, and neither skill-list column empty for every
  duty). Practices are not gated for non-vacuity, because one duty ("everyone")
  legitimately derives zero practices. The gates are proven to discriminate: each
  fires on a planted violation and writes no output, and passes a valid control.
- A SOFT cross-check (reported, not gated): the duty-side "Responsible
  Deliverables" against the deliverable-side "Duty Who Owns the Deliverable"
  column. They do not mirror cleanly (agree 119, only-duty-side 14,
  only-deliverable-side 7), so the duty side is the single owner and the
  disagreement is only reported. The deliverable-side owning-duty link is deferred;
  the roughly 15% disagreement is reconciled at source before that direction is
  ever materialized, so the two stories cannot conflict.
- Deferred to later passes, wired from each class as it is built: a duty's tools,
  methodologies, workshops, project milestones, team function and job function,
  duty-to-duty relationships, and the career-transition columns. The "First Step
  to Learn" column is not modeled this pass.
- Verified with rdflib: schema 662 triples; schema plus all instance files 10,924;
  all 18 duties typed and carrying all four prose fields and their owned links;
  3,723 distinct owned links, every one resolving to a real Activity, Deliverable,
  or Skill; zero stored `dutyRequiresSkill` or `dutyInvolvesPractice` triples
  (derived only); none of the inverse properties asserted in the data; the three skill chains
  and three practice chains declared on the schema; derived skills per duty range
  15–115 (17 distinct sets across the 18 duties); `duties.ttl` has zero
  replacement characters.

## [0.10.0] — DRAFT (unreleased)

Deliverable-class instance data (A-Box) added, in `data/deliverables.ttl`.

- The 108 deliverables as named individuals that reference the schema. Each
  carries a plain-language description (`rdfs:comment`), two verbatim explainer
  prose fields (why it matters, how it relates to the other deliverables), a
  learn-more source, and the activities it requires.
- Schema additions: `spf:deliverableRequiresActivity` (inverse
  `spf:activityRequiredByDeliverable`) for the "Required Activities" column; a
  new `spf:deliverableInvolvesPractice` (inverse `spf:practiceInvolvedInDeliverable`);
  and two datatype properties `spf:deliverableImportance` and
  `spf:deliverableRelationToDeliverables`.
- Single source by derivation, not storage: a deliverable's required skills and
  involved practices are NOT stored. They are DERIVED with `owl:propertyChainAxiom`
  from the activities the deliverable requires —
  `deliverableRequiresSkill <= deliverableRequiresActivity o activityRequiresSkill`
  and `deliverableInvolvesPractice <= deliverableRequiresActivity o activityInvolvesPractice`
  — so the skills and practices live once (on the activities) and cannot drift
  (the same derive-don't-store pattern used for practice mindset and habits in
  0.3.0). The source "Required Skills" (up to 226 entries deep) and "Required
  Practices" columns are exactly this union, so storing them would be a second copy.
- One home for the activity↔deliverable edge: the pre-existing
  `spf:activityProducesDeliverable` was removed, since the same edge is now owned
  by `spf:deliverableRequiresActivity` (its inverse gives the Activity→Deliverable
  direction). Two properties for one edge would be a drift risk the moment both
  were populated. The `produces`/`producedBy` family stays for the other
  producers (project, workshop, job function, specialization).
- The one owned link, deliverable → activity, is written once from the
  deliverable side; the inverse is free via `owl:inverseOf`. 241 links.
- Generated by `tools/build_deliverable_instances.py`, which fails closed on six
  checks: every prose field non-empty, a learn-more URL present, slug
  uniqueness, referential integrity (every required activity resolves to an
  Activity individual, and every "Required Skills"/"Required Practices" value to a
  Skill/Practice individual — an unresolvable value stops the build, it is never
  silently dropped), the deliverable↔activity pairs MIRROR the activities' own
  "Associated Deliverables" column exactly (241/241), and — the single-source
  gate — the source "Required Skills"/"Required Practices" columns equal the union
  of each required activity's skills/practices (108/108), proving the property
  chains reproduce the source rollup so dropping the stored columns loses nothing.
- Deferred to later passes, wired from each class as it is built: deliverable to
  project milestone (delivered-at and marks), workshop, owning duty, company type
  and project type, and the hand-off story arc (the "Hand-Off Deliverables Map"
  column holds story-arc labels like "Part 1: Empathy Building", not deliverables).
  The "How Does This Deliverable Relate to Other Deliverables?" column is prose
  (modeled as `spf:deliverableRelationToDeliverables`), not a deliverable-to-
  deliverable link, so no structured ordering is asserted this pass.
- Verified with rdflib: schema 564 triples; schema plus all instance files 6,977;
  all 108 deliverables typed and carrying both prose fields; all 241
  requires-activity links resolve to an Activity; the two property chains,
  materialized from the built files, reproduce the curated source rollup for all
  108 deliverables; zero deliverable→skill or deliverable→practice triples are
  stored (derived only); `deliverables.ttl` has zero replacement characters.

## [0.9.0] — DRAFT (unreleased)

Activity-class instance data (A-Box) added, in `data/activities.ttl`.

- The 100 activities as named individuals that reference the schema. Each carries
  a plain-language description (`rdfs:comment`), three verbatim explainer prose
  fields (why it matters, how it relates to the work around it, how to carry it
  out), a learn-more source, the hard skills it requires, and the practices it
  involves.
- Schema additions: `spf:activityRequiresSkill` (a sub-property of the shared
  `requiresSkill` family — everything ties back to skills) for the "Required Hard
  Skills" column; a new `spf:activityInvolvesPractice` (inverse
  `spf:practiceInvolvedInActivity`) for the "Practices" column; and three datatype
  properties `spf:activityImportance`, `spf:activityRelationToWork`, and
  `spf:activityHowTo`.
- Single source: the activity-to-skill (1,805) and activity-to-practice (647)
  links are written once from the activity side; the inverses are free via
  `owl:inverseOf`. `rdfs:label`, `rdfs:comment`, and `rdfs:seeAlso` are reused.
- Note on the "Practices" column: it is near-constant — 77 of 100 activities list
  all seven practices (only 3 distinct sets in the whole file) — so the
  involves-practice links carry little discriminating information. They are
  modeled as given, at the maintainer's direction.
- Generated by `tools/build_activity_instances.py`, which fails closed if a prose
  field is empty, a learn-more URL is missing, two activity names collide on a
  slug, or a referenced skill or practice does not resolve to an existing
  individual.
- Deferred to later passes, wired from each class as it is built: activity to
  deliverable, milestone, tool, duty (including the RACI columns, which need a
  Team-Function decision), job specialization, and methodology.
- Verified with rdflib: schema 533 triples; schema plus all instance files 6,056;
  all 100 activities typed and carrying four prose fields; all 1,805
  requires-skill and 647 involves-practice links resolve to a Skill or Practice;
  `activities.ttl` has zero replacement characters.

## [0.8.0] — DRAFT (unreleased)

Namespace migrated to match the renamed repository (`skills-and-practices-mcp`).

- The namespace IRI moved from
  `https://techfleetworks.github.io/skills-and-practices-ontology/ns#` to
  `https://techfleetworks.github.io/skills-and-practices-mcp/ns#`, so the ontology
  resolves under the repository's own GitHub Pages path once Pages is enabled.
  This renames every term (`spf:Skill` is now
  `.../skills-and-practices-mcp/ns#Skill`): a breaking change to every IRI, taken
  now while the ontology is a pre-1.0 draft with no external consumers and no
  resolving IRIs yet.
- The ontology IRI, its `owl:versionIRI` (now `.../ns/0.8.0`), and the
  `@prefix spf:` of the schema and all three data files move together, so schema
  and data still share one namespace.
- Single source for the namespace: the two generators no longer hard-code it.
  They read the `@prefix spf:` line from the schema (`read_namespace`), so the
  namespace has exactly one owner — the schema — and a future rename touches only
  that one line. The generators fail closed if the schema has no `@prefix spf:`.
- No content changed: the schema is still 510 triples and schema-plus-instances
  still 2,881; only the namespace string differs.
- Verified with rdflib on the new namespace: all 115 skills, 7 practices, and 44
  components are typed by the schema's classes (which holds only if data and
  schema resolve each term to the same IRI); all 592 improves and 14 prerequisite
  links resolve; `owl:versionIRI` reads `.../ns/0.8.0`; `skills.ttl` has zero
  replacement characters.
- Scope: this is the ontology repo only. The framework repo keeps its own
  namespace (`.../skills-and-practices-framework/ns#`) for its auto-generated
  JSON-LD vocabulary and is unaffected by this rename. Whether to unify the two
  namespaces is a separate open question, not settled here.

## [0.7.0] — DRAFT (unreleased)

Skill-class instance data (A-Box) added, in `data/skills.ttl`.

- The 115 skills (92 Technical, 23 Interpersonal) as named individuals that
  reference the schema. Each carries its type, three verbatim prose fields (an
  everyday example, how it is carried out daily, why it matters), a learn-more
  source, the practices that help improve it, and, where present, its
  prerequisite skills.
- Schema additions: `spf:SkillType` with two controlled individuals
  (`spf:skill-type-technical`, `spf:skill-type-interpersonal`) and the
  `spf:skillType` property; three datatype properties `spf:skillExample`,
  `spf:skillDailyUse`, and `spf:skillImportance`; and a new relationship
  `spf:skillImprovedByPractice` (inverse `spf:practiceImprovesSkill`) for the
  "Practices Needed to Improve" column, kept distinct from the existing
  `spf:practiceShapesSkillUse` (how a skill is applied).
- Single source: the skill-to-practice "improves" links (592) and the
  skill-to-skill prerequisite links (14) are written once from the skill side;
  the inverses are free via `owl:inverseOf`. The existing
  `spf:hasPrerequisiteSkill` is reused; `spf:skillStrengthens` stays schema-only
  because the source has no instance data for it.
- Generated by `tools/build_skill_instances.py`, which fails closed if a skill's
  type is not Technical or Interpersonal, a prose field is empty, a learn-more
  URL is missing, or a referenced practice or prerequisite skill does not
  resolve to an existing individual.
- Deferred to later passes, wired from each class as it is built: skill to
  activity, duty, job function, milestone, and job industry.
- Verified with rdflib: schema 510 triples; schema plus all instance files
  2,881; all 115 skills typed and carrying three prose fields; all 592 improves
  and 14 prerequisite links resolve to a Practice or Skill; skills.ttl has zero
  replacement characters (curly apostrophes preserved).

## [0.6.0] — DRAFT (unreleased)

Practice-to-practice "requires" links added.

- New property `spf:practiceRequiresPractice` (with inverse
  `spf:practiceRequiredBy`, declared once): a directed dependency between
  two practices. Not symmetric (the data has one-way pairs), not transitive
  (the links are near-fully-connected, so a closure says nothing), and
  irreflexive (no practice requires itself).
- 31 links written into `data/practices.ttl` from the "Other Practices
  Required" column (for example, Shared Ownership requires Empowerment,
  Psychological Safety, Collective Decision Making, and Continuous
  Improvement). 11 pairs are mutual, which is why the property is left
  neither symmetric nor asymmetric.
- The generator fails closed if a required practice is unknown, if a practice
  requires itself, or if the column and its mirror field disagree.
- Verified with rdflib: schema 478 triples; schema plus both instance files
  1,432; all 31 endpoints are practices, no self-references.

## [0.5.0] — DRAFT (unreleased)

Practice-vs-Skill distinction added: one shared explainer that both the
Practice and the Skill class point to.

- New classes: Distinction, Trait Point, and its three kinds Practice Trait,
  Skill Trait, Shared Trait; one composition sub-property
  `spf:distinctionComprisesPoint`. `spf:statementText` now also carries a
  trait point's wording.
- `spf:Practice` and `spf:Skill` each point to the one resource with
  `rdfs:seeAlso`, so the explainer is never copied per practice.
- Instance data in `data/practice-skill-distinction.ttl`: 21 atomic typed
  points (9 practice traits, 10 skill traits, 2 shared traits), taken
  verbatim from the "Difference between Practices and Skills" column.
- Generated by `tools/build_practice_instances.py`, which fails closed if
  that column is not identical across all 7 practices, or if any point is
  not verbatim from the source cell.
- Verified with rdflib: schema 469 triples; schema plus both instance files
  1,392 triples; both classes resolve to the distinction, and all 21 points
  are typed and carry their text.

## [0.4.0] — DRAFT (unreleased)

Practice-class instance data (A-Box) added, in `data/practices.ttl`.

- The 7 practices, the 44 components, and each component's atomic beliefs,
  behaviors, and self-checks (187 atoms: 53 beliefs, 76 behaviors, 58
  self-checks), as named individuals that reference the practice structure.
- One schema addition: `spf:statementText`, the exact wording of a single
  belief, behavior, or self-check. The atoms are nodes, not strings, so
  measurement can later attach to each one.
- Single source held by construction: a practice's components are written
  once (the reverse is free via `owl:inverseOf`); mindset and habits are not
  stored, a reasoner derives them from the component links through the
  property chains; learn-more is labelled once per URL. A shared component
  (Trust is in five practices) is one node every practice points to.
- Generated from the framework CSVs plus the curated atom split
  (`tools/practice-atoms.json`) by `tools/build_practice_instances.py`, which
  fails closed on two checks: every atom's words come from its source cell,
  and the two membership columns agree (87 pairs).
- Deferred to a later pass: practice to skill, activity, duty, milestone, and
  workshop links (they need those classes' instances, and the repeated skills
  column vetted), the practice-to-practice "requires" links, the
  Practice-vs-Skill distinction resource, and all measurement.
- Verified with rdflib: schema 445 triples; schema plus instances 1,302
  triples; the mindset and habits chains resolve (Shared Ownership: 17
  components give 24 beliefs and 35 behaviors).

## [0.3.0] — DRAFT (unreleased)

Practice internal structure added. The Practice class is deepened to its parts.

- New classes: Component, Belief, Behavior, Self-check, Maturity Level.
- A practice is built from components; a component is made up of beliefs,
  behaviors, and self-checks. Modeled by reusing the existing transitive
  `spf:comprises` family, so no new composition link is invented and
  Practice to Belief/Behavior is inferred for free.
- Mindset and habits are derived from the component links by
  `owl:propertyChainAxiom` and are never stored. One owner, no copy.
- The shared 0 to 3 maturity ladder: four levels, each with its own
  descriptors, defined once and used by every practice.
- Flagged `# PENDING` for a later pass: measurement (scoring a person per
  item and on the ladder), the Practice-vs-Skill distinction resource, and
  where the instance data (the 7 practices, 44 components, and their beliefs)
  will live. None of that is in this schema file.
- Verified with rdflib: 442 triples, 23 classes, 42 object properties,
  43 sub-properties, 2 datatype properties, 91 definitions.

## [0.2.0] — DRAFT (unreleased)

Initial curated T-Box, split out into its own repository.

- Namespace set to `https://techfleetworks.github.io/skills-and-practices-ontology/ns#`; the framework repo's JSON-LD `spf:` prefix points here too, so data and schema share one namespace.
- 18 Data Type classes (15 defined from the data-types matrix; 3 flagged pending).
- Curated relationship vocabulary: inverses declared once via `owl:inverseOf`;
  recurring matrix relationships modeled as shared super-properties with per-kind
  sub-properties.
- Coverage: the Skills relationships in full, plus structural relationships
  (work-spine, composition, ordering, tool-use, stakeholder-facing, roles) across
  all 15 participating kinds.
- Verified with rdflib: 358 triples, 18 classes, 40 object properties,
  39 sub-properties, 16 inverse pairs, 5 transitive, 7 symmetric, 78 definitions.

Open modeling calls are flagged inline with `# PENDING`. Not yet a stable contract.
