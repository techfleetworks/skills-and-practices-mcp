# Changelog

All notable changes to the SPF ontology are recorded here.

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
