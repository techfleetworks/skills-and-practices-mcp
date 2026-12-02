# Skills & Practices Framework — Ontology

The curated **OWL/RDF ontology (T-Box)** for the TechFleet [Skills & Practices
Framework (SPF)](https://github.com/techfleetworks/skills-and-practices-framework).

This repo holds the **schema only** — the Data Type classes and the curated
relationship vocabulary. The instance data (the records and their links) stays in
the framework repo's `data/` files and references this schema by namespace. The
schema is small and stable by design; the data is large and lives where it already
lives.

> **Status: DRAFT `0.2.0` — under active co-creation. Not yet a stable contract.**
> Open modeling calls are flagged inline with `# PENDING`. See
> [Open decisions](#open-decisions).

## What's here

| File | What it is |
| --- | --- |
| [`ontology/spf-ontology.ttl`](ontology/spf-ontology.ttl) | The T-Box: 18 classes + the relationship vocabulary, in Turtle. |

## The model, in brief

- **18 Data Type classes** (Skill, Practice, Duty, Milestone, Deliverable,
  Activity, Tool, Workshop, …). 15 carry a definition taken from the framework's
  data-types matrix; 3 are flagged — the source has none.
- **A curated relationship vocabulary with inverses declared once.** Every
  relationship is asserted in **one** direction; its reverse is declared with
  `owl:inverseOf` and derived by a reasoner — one owner per fact, bidirectionality
  for free. Relationships that recur across kinds (requires-skill, produces,
  comprises, precedes, uses-tool, serves) are shared **super-properties** with
  per-kind **sub-properties** that keep the exact matrix sentence as their
  definition.

Parses with `rdflib`: **358 triples · 18 classes · 40 object properties ·
39 sub-properties · 16 inverse pairs · 5 transitive · 7 symmetric ·
78 definitions.**

## Validate it

```bash
pip install rdflib
python - <<'PY'
import rdflib
g = rdflib.Graph(); g.parse("ontology/spf-ontology.ttl", format="turtle")
print(len(g), "triples")
PY
```

## Namespace

```
https://techfleetworks.github.io/skills-and-practices-ontology/ns#
```

The ontology — and the framework's published JSON-LD data — share this namespace. The
framework repo's build (`tools/build-jsonld.mjs` + `schema/context.jsonld`) points its
`spf:` prefix here, so every record is typed by this ontology's classes. (Making the IRI
actually resolve to the ontology still needs GitHub Pages enabled on this repo — see
Roadmap.)

## Open decisions

Flagged, not yet resolved — deliberate `# PENDING` markers, not oversights:

1. **`skillStrengthens`** — modeled as symmetric. Is strengthening mutual?
2. **`practiceShapesSkillUse`** — one relationship, or two?
3. **The soft "varies-by-context" cells** (company type / industry) — scaffolded
   as comments, not wired, because the source prose is weak / one-directional.
4. **3 classes** (Workshop Step, Workshop Template Section, Project Type) need
   descriptions.
5. **"Transferable skills across industries"** — reads as a *trait* of a skill,
   not an edge.

## Roadmap

- Resolve the open decisions above.
- Wire the remaining kind-rows (the full bidirectional matrix across all 15 kinds).
- A full architectural review before `0.2.0` goes from draft → released.
- Serve the ontology over MCP + a web API, and make it importable by agents, apps,
  and other MCP servers.

## License

Dual-licensed — see [LICENSE](LICENSE), carried over from the framework.

## Relationship to the framework

- **[skills-and-practices-framework](https://github.com/techfleetworks/skills-and-practices-framework)** — the product: data, site, API, viewers.
- **this repo** — the curated schema that data conforms to.
