# ADR-0005: A job function's required activities are derived from its duties (Responsible + Accountable), not stored

- Status: accepted
- Date: 2026-12-13
- Deciders: the maintainer (mdenner1234) and the ontology build agent

## Context and problem statement

`spf:jobFunctionRequiresActivity` was modelled as an **owned, stored** link: the build read
`job_functions.csv` → "Required Activities" and wrote 242 edges, one hand-list per role.
ADR-0004 registered that column as the predicate's sole owner and recorded a 21-edge
`owner-superset` allowlist against a disagreeing duplicate (the four
`agile_methodologies.csv` "<Role> Tasks Involving the Methodology" columns), with the
upstream follow-up: "reconcile the two columns in Baserow, then shrink the allowlist."

Reconciling in Baserow surfaced the real shape of the data: in the live base,
`job_functions."Required Activities"` is **not a hand-kept list**. It is a **Lookup field**,
rolled up *through the row's Associated Duties* from each duty's activities. A job function
has exactly one editable activity-bearing link — its duties — and its "Required Activities"
is a view of them. Storing that lookup in the ontology stores a rollup that can silently
drift from the duty data it is computed from, which is exactly the single-source rule this
project enforces everywhere else (ADR-0004; [[spf-ontology-single-source]]).

The maintainer's decision: a job function's required activities are, by definition, the
activities its duties are **Responsible or Accountable** for (the R and A of the duties'
RACI), excluding Consulted and Informed. That definition is to live in the ontology.

The ontology already stores, per duty, the exact relations this needs:
`spf:dutyComprisesActivity` (Responsible, `duties.csv` "Responsible Tasks") and
`spf:dutyAccountableForActivity` (Accountable, "Accountable Tasks"), both registered
owners. So the required-activities fact can be *derived* and never stored.

## Decision drivers

- A job function's required activities must have one owner. The duties already own the
  underlying R/A activities; a second stored copy on the job function can only drift.
- "Required = Responsible + Accountable of the duties" is the maintainer's definition and
  must be the definition the ontology computes, independent of any Baserow lookup config.
- The fix must make the drift ADR-0004 tolerated **structurally impossible**, not merely
  allow-listed.
- Every property chain must bottom out in stored properties, because the gate
  (`tools/check_ontology.py`) evaluates each `owl:propertyChainAxiom` against the stored
  A-Box and requires it to derive ≥ 1 link.

## Considered options

1. **Reconcile the two Baserow columns upstream and keep the stored link** (the ADR-0004
   follow-up). Fixes the 21 recorded edges but leaves `jobFunctionRequiresActivity` a
   stored rollup of a lookup, free to drift again, and keeps a hand-list where a
   derivation belongs.
2. **Derive `jobFunctionRequiresActivity` from the duties' Responsible + Accountable
   activities** (this decision): two `owl:propertyChainAxiom`s, stop storing it, drop its
   registry entry and allowlist.
3. **Keep the status quo:** store from "Required Activities" with the 21-edge allowlist.
   Rejected: it is the modelling that let a lookup masquerade as an owned list.

## Decision outcome

Chosen: **option 2.**

- Schema (`ontology/spf-ontology.ttl`): `spf:jobFunctionRequiresActivity` becomes DERIVED,
  with two chains (mirroring the existing `spf:dutyRequiresSkill` multi-chain pattern):
  - `( spf:jobFunctionComprisesDuty spf:dutyComprisesActivity )` — Responsible,
  - `( spf:jobFunctionComprisesDuty spf:dutyAccountableForActivity )` — Accountable.
  Consulted and Informed are excluded. The free inverse is kept.
- `spf:jobFunctionInvolvesPractice` (which derived *through*
  `jobFunctionRequiresActivity`) is rewritten to two three-link chains that pass through
  the same duty relations (`… spf:dutyComprisesActivity spf:activityInvolvesPractice` and
  `… spf:dutyAccountableForActivity spf:activityInvolvesPractice`), so every chain still
  bottoms out in stored properties.
- Generator (`tools/build_jobfunction_instances.py`): `jobFunctionComprisesDuty` is now the
  job function's one owned link. "Required Activities" and "Practices" become unconsumed
  source columns.
- Registry (`ontology/source-of-truth.json`): the `jobfunction-requires-activity` entry is
  removed (a derived predicate stores nothing, so it is not a registered stored link),
  which also removes the 21-edge allowlist and the `agile_methodologies` duplicate record.

Effect on the data: the required-activity set changes from the old 242 stored edges to
**313** derived edges (added 76, removed 5). The derived set is a superset of the old for
every role except UI Designer, which sheds 5 activities its duties are not Responsible or
Accountable for — the hand-list extras the stored model carried.

### Consequences

Good:

- The required-activities fact now has one owner (the duties). It **cannot** be stored:
  because the predicate carries `owl:propertyChainAxiom`, the gate's derived-must-not-be-
  stored rule rejects any stored `jobFunctionRequiresActivity` triple — including one a
  future agent might build from the `agile_methodologies` columns. The drift ADR-0004
  allow-listed is now structurally impossible, a stronger guarantee than the allowlist.
- The `agile_methodologies` per-role columns are no longer a duplicate of any owned fact;
  they are unused source data, so they drop out of the registry cleanly.
- The definition ("Responsible + Accountable of the duties") lives in the schema, legible
  and independent of Baserow's lookup configuration.

Costs and honest limits:

- The derived set (313) differs from the published 0.35.0 stored set (242). This is an
  intended correction, not a regression: the stored set was a lookup rollup; the derived
  set is the maintainer's definition. Consumers of 0.35.0 `jobFunctionRequiresActivity`
  see a changed extension at 0.36.0.
- Unlike the three skill/deliverable rollups, this derivation is **not** proven against a
  faithful source column at build time (there is no column equal to R+A by construction),
  so its correctness rests on the duty R/A data and the two chains, not on a column
  cross-check. The duty R/A relations remain registered, owned, and gated.
- `job_functions.csv` "Required Activities" (a Baserow lookup) and the `agile_methodologies`
  per-role columns are left in the source untouched; the ontology no longer reads either.

### Confirmation

Held to the code by: the architecture gate (`tools/check_ontology.py`) treating
`jobFunctionRequiresActivity` as derived (13 derived properties, 0 stored triples) and
rejecting any stored occurrence; the source-of-truth keystone passing at 44 registered
stored links with no `jobFunctionRequiresActivity` entry; and a discriminating test in
`tests/test_gates.py` that plants a stored `spf:jobFunctionRequiresActivity` triple and
requires the gate to fail with the derived-must-not-be-stored message. The derived counts
(313 activity, 76 practice links, every job function non-empty) were recomputed from the
two chains against the A-Box.

## More information

- Resolves the upstream role→activity reconciliation follow-up recorded in ADR-0004 by a
  different route (derive from duties rather than reconcile two hand-lists). ADR-0004's
  registry-and-keystone decision stands; only its `jobfunction-requires-activity` entry and
  allowlist are removed here.
- Follows the multi-chain derive-don't-store pattern already used by `spf:dutyRequiresSkill`
  and `spf:dutyInvolvesPractice`.
- Standing rule: [[spf-ontology-single-source]].
