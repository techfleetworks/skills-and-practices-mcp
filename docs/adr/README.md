# Architecture Decision Records

This directory holds the Architecture Decision Records (ADRs) for the SPF ontology repo:
one short file per architecturally significant decision, capturing the context, the options
considered, the option chosen, and the consequences accepted.

Until now this repo recorded its per-class build decisions inline (schema `ATTRIBUTES` notes
+ `CHANGELOG` + the test suite), which suited data-shaped choices with one obvious owner. The
deep-reasoning serving layer (`docs/design/deep-reasoning-serving-layer.md`) introduces
genuine design choices with real trade-offs — weight semantics, context modelling, closed-world
contracts — that warrant their own records. That design doc anticipated this: "Each decision
below becomes its own ADR when it is built."

## Format

- Markdown ADRs (MADR), one decision per file, named `NNNN-short-title.md` with a
  zero-padded four-digit id assigned sequentially and never reused.
- Status is one of `proposed`, `accepted`, `superseded by ADR-NNNN`, `deprecated`.
- ADRs are immutable once accepted. A reversal does not edit the old record; it adds a new
  ADR and marks the old one `superseded`, linked both ways.

## Index

| ADR | Title | Status |
|---|---|---|
| [0001](0001-g2-weight-semantics-computed-centrality.md) | G2 importance weights = computed centrality | accepted |
| [0002](0002-milestone-contribution-weight-carrier.md) | Milestone-contribution weight carrier = reified node | accepted |
| [0003](0003-g2b-skill-practice-duty-milestone-contributions.md) | G2b: skill / practice / duty milestone contributions | accepted |
| [0004](0004-source-of-truth-registry.md) | Source-of-truth registry makes cross-source drift structurally impossible | accepted |
| [0005](0005-jobfunction-requires-activity-derived-from-duties.md) | Job function required activities derived from duties (Responsible + Accountable) | accepted |
| [0006](0006-duty-deliverable-reverse-fidelity-check.md) | Duty→deliverable duplicate cross-checked as a reverse owner-superset drift gate | accepted |
