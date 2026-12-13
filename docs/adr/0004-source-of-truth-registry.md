# ADR-0004: A committed source-of-truth registry makes cross-source drift structurally impossible

- Status: accepted
- Date: 2026-12-13
- Deciders: the maintainer (mdenner1234) and the ontology build agent

## Context and problem statement

Every fact in the ontology is meant to have one owner: one source column that the
build reads, with everything else derived (`owl:propertyChainAxiom`), the reverse left
to `owl:inverseOf`, and any second copy of the same fact cross-checked and never stored.
That discipline holds **inside** the ontology. It does not, on its own, hold at the
**source**.

The framework source is a set of hand-maintained Baserow tables exported as CSVs. The
same real-world fact is sometimes entered in more than one column, in more than one
table, by hand, with nothing linking the copies. They drift. A concrete case found on
2026-12-13: "which activities a role performs" is entered in both
`job_functions.csv` → "Required Activities" (the stored owner of
`spf:jobFunctionRequiresActivity`, 242 links) **and** in `agile_methodologies.csv`'s
four "<Role> Tasks Involving the Methodology" columns (a generic role→task list copied
across every methodology row). The two disagree on 21 role→activity edges, concentrated
in Product Owner (the owner column is missing core activities such as "Requirements
Gathering" and "Release Scope Definition").

The ontology never introduced this drift; it faithfully reflects whichever column a
generator reads. But two failure modes remain open:

1. **Silent absorption.** A generator that reads one of the duplicate columns pulls the
   drifted data in with no signal that a disagreeing copy exists.
2. **A second owner.** A future agent that has lost the context of this session could
   "discover" the duplicate column and build a *second* predicate from it (for example
   `spf:jobFunctionAgileActivity`), materializing the drift as two owned links for one
   fact. Nothing would stop the commit.

The knowledge that prevents this — "column X is the owner of fact F; columns Y, Z are
duplicates of F that must agree" — currently lives only inside individual generators
(as ad-hoc mirror and drift checks, spread across fourteen `build_*.py` files). A
generator only guards the duplicates *its own author knew about*. There is no single,
committed place that a context-losing agent would read first, and no gate that forces
a new stored link to declare its owner.

## Decision drivers

- A fact must have exactly one owner, and that must be checkable by a machine, not by
  an agent remembering it.
- Source-side drift must become a loud build failure, never a silent import.
- The guarantee must survive an agent that has lost all conversational context.
- The CI gate must keep running on repo files alone — it cannot read the framework CSVs
  (they are not in the repo), as ADR-era `tools/check_ontology.py` already requires.

## Considered options

1. **Keep the status quo:** per-generator mirror and drift checks, added by hand each
   time an author happens to notice a duplicate column.
2. **A committed source-of-truth registry plus a two-tier gate** (this decision): one
   JSON file declares, for every stored entity-link predicate, its single owner column
   and its known duplicate columns; a CI rule enforces registration and single
   ownership on repo files; a build-time check cross-checks the declared duplicates
   against their owners using the CSVs.
3. **Fix the source only:** replace the duplicate Baserow columns with one link field
   plus rollups so the database itself has one owner, and change nothing in the repo.

## Decision outcome

Chosen: **option 2**, the registry plus two-tier gate.

- `ontology/source-of-truth.json` lists every stored entity-link predicate. Each entry
  classifies the predicate as `source` (owned by one file+column), `controlled` (a
  source column resolved to a controlled-vocabulary individual), `computed` (derived at
  build from other owned edges, e.g. the milestone-contribution weights, held true by
  their own recompute-and-diff gate) or `internal` (a within-class structural link).
  A `source`/`controlled` entry names its one owner and any known duplicate columns,
  each duplicate carrying a `check` (`must-agree`, `owner-superset`, or
  `drift-allowlist` with an explicit edge list).
- **CI keystone** (`tools/check_ontology.py`, repo files only): every stored
  entity-link predicate in the data must be registered; each predicate is registered
  once; the set of owner columns and the set of declared-duplicate columns are
  **disjoint** (a column known to be a duplicate can never be registered as an owner);
  every registered predicate is declared in the schema. Fail-closed.
- **Build-time fidelity** (`tools/check_source_fidelity.py`, needs the framework CSVs,
  not run in CI): for every declared duplicate, read the owner column and the duplicate
  column from the CSVs, resolve both to the same entities, and fail unless they satisfy
  the declared `check`. A `drift-allowlist` fails the moment the real drift grows beyond
  the recorded edges, and warns when a recorded edge has been reconciled upstream.

Option 3 is the deepest fix and is **not rejected** — it is the right upstream change
and is recorded as follow-up — but it is a source-side project that does not protect the
repo today, and it cannot prevent a future second-owner commit. Option 1 is what exists
and is exactly what let this drift stay invisible, so it is rejected as the sole
mechanism.

### Consequences

Good:

- A stored link cannot be committed without declaring its single owner (the keystone
  rejects an unregistered predicate), so a context-losing agent is forced to classify a
  new column instead of silently creating a second owner.
- A column already known to be a duplicate can never become an owner (the disjointness
  rule), which blocks the precise second-owner move this ADR was written about.
- Declared source drift is a build failure, not a silent import, and the allowlist makes
  every tolerated drift edge explicit and reviewed.
- The ad-hoc per-generator knowledge is consolidated into one file a newcomer reads
  first.

Costs and honest limits:

- The registry enforces what is **declared**. The keystone guarantees no *second owner*
  and no *unregistered stored link*; it cannot, from repo files alone, discover a
  brand-new duplicate column that no one has registered. The build-time fidelity check
  cross-checks only the duplicates that are declared. Populating the full duplicate map
  for every fact is incremental; this ADR ships the keystone for all predicates and the
  fidelity cross-check for the role→activity duplicate that prompted it.
- The deepest drift cause is upstream (two hand-maintained columns). The registry makes
  the ontology immune and surfaces the drift; it does not edit Baserow.
- The build-time check needs the CSVs, so it cannot run in CI; it runs where the
  generators run. CI enforces only the repo-only keystone.

### Confirmation

Held to the code by: the keystone rule in `tools/check_ontology.py` with discriminating
tests in `tests/test_gates.py` (an unregistered stored predicate fails; a predicate
registered as both owner and duplicate fails; a registered predicate absent from the
schema fails); and `tools/check_source_fidelity.py` with a test that a planted,
undeclared role→activity drift edge fails while the recorded allowlist passes.

## More information

- Implements and generalizes the single-source discipline of ADR-era
  `tools/check_ontology.py` and the per-generator mirror/drift checks.
- The role→activity drift and its allowlist are recorded in
  `ontology/source-of-truth.json` under `jobfunction-requires-activity`.
- Follow-up (upstream): reconcile `job_functions.csv` "Required Activities" against the
  `agile_methodologies.csv` per-role columns in Baserow, then shrink the allowlist.
