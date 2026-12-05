# Changelog

All notable changes to the SPF ontology are recorded here.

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
