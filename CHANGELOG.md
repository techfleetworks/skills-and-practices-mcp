# Changelog

All notable changes to the SPF ontology are recorded here.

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
