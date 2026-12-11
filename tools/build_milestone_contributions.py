#!/usr/bin/env python3
"""
Build the milestone-contribution weights (data/milestone-contributions.ttl): the
G2 serving-layer increment for ACTIVITIES (see docs/adr/0001 for the measure and
docs/adr/0002 for the reified-node carrier).

A MilestoneContribution is a measured, DERIVED fact. For an activity A and a
milestone M, its weight is:

    weight(A, M) = | { deliverable D : D spf:deliverableMarksMilestone M
                                   and D spf:deliverableRequiresActivity A } |

i.e. how many of M's deliverables require A. A higher weight means more of the
milestone's work depends on the activity; the number ranks importance WITHIN one
milestone and is not comparable across milestones.

This is a pure function of edges already in the built graph
(deliverableMarksMilestone and deliverableRequiresActivity, both owned in
data/deliverables.ttl). Nothing here is a new source fact: there is no new Baserow
column. The weights are MATERIALIZED here at build time so the serving layer can
answer "the most important activities to milestone M" (Q4a) as one ranked lookup,
and they are held to the owned edges by a recompute-and-diff gate (the generator is
byte-deterministic; the test suite rebuilds it into a temp file and diffs). A
hand-edited weight cannot survive that gate.

The weight is carried on a REIFIED node (spf:MilestoneContribution) rather than on
an edge, because a weight belongs to the (activity, milestone) PAIR and the weighted
pairs do not coincide with any existing activity-to-milestone edge
(spf:activityReachesMilestone has a different provenance). Later increments add
sibling spf:contributionFrom{Skill,Practice,Duty} on the same node shape.

The spf:milestone-all-milestones aggregate is EXCLUDED (it is not a progress
milestone; its weights would conflate a global sum with a per-milestone rank),
consistent with how milestone ordering (0.18.0) excluded it.

Single source: the deliverable edges remain the sole owner. This file stores only a
derived count, re-derivable at any time from those edges.

Fail-closed: a missing input, an unparsable schema or one missing the class or any
of the three written properties with the shape this generator depends on, a built
graph with zero deliverableMarksMilestone or zero deliverableRequiresActivity edges
(a drained or drifted input), an edge whose activity or milestone target is not a
typed individual in the sibling A-Box file, an ambiguous aggregate (more than one
milestone labelled "All Milestones"), or two (activity, milestone) pairs that
collide to one contribution IRI is an ERROR (exit 1) before anything is written. The
one write happens only after every check passes.

Run:  python tools/build_milestone_contributions.py
"""
import argparse
import re
import sys
from pathlib import Path

from rdflib import Graph, Literal, Namespace, OWL, RDF, RDFS, XSD

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
DEFAULT_SCHEMA = REPO_ROOT / "ontology" / "spf-ontology.ttl"
DEFAULT_OUT = REPO_ROOT / "data" / "milestone-contributions.ttl"
DEFAULT_DELIVERABLES_TTL = REPO_ROOT / "data" / "deliverables.ttl"
DEFAULT_ACTIVITIES_TTL = REPO_ROOT / "data" / "activities.ttl"
DEFAULT_MILESTONES_TTL = REPO_ROOT / "data" / "milestones.ttl"

CLS = "MilestoneContribution"
FROM_ACTIVITY = "contributionFromActivity"      # MilestoneContribution -> Activity
TO_MILESTONE = "contributionToMilestone"        # MilestoneContribution -> Milestone
WEIGHT = "contributionWeight"                   # MilestoneContribution -> xsd:integer

MARKS = "deliverableMarksMilestone"             # Deliverable -> Milestone (owned)
REQUIRES = "deliverableRequiresActivity"        # Deliverable -> Activity (owned)

AGG_LABEL = "All Milestones"                     # the aggregate, excluded from weights


def die(msg):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(1)


def read_namespace(schema_path):
    m = re.search(r"@prefix\s+spf:\s+<([^>]+)>", schema_path.read_text(encoding="utf-8"))
    if not m:
        die(f"no '@prefix spf:' line found in schema {schema_path}")
    return m.group(1)


def local(iri):
    return str(iri).rsplit("#", 1)[-1]


def bind_schema(schema_path, ns):
    """Confirm the class and the three written properties exist with the SHAPE this
    generator depends on, read from the schema. Dies on drift."""
    NS = Namespace(ns)
    g = Graph()
    try:
        g.parse(data=schema_path.read_text(encoding="utf-8"), format="turtle")
    except Exception as e:
        die(f"could not parse schema {schema_path}: {e}")
    if (NS[CLS], RDF.type, OWL.Class) not in g:
        die(f"schema does not declare spf:{CLS} as an owl:Class")

    def require(prop, kind, dom, rng):
        if (NS[prop], RDF.type, kind) not in g:
            die(f"schema does not declare spf:{prop} as {local(kind)}")
        if (NS[prop], RDF.type, OWL.FunctionalProperty) not in g:
            die(f"spf:{prop} must be an owl:FunctionalProperty")
        if (NS[prop], RDFS.domain, NS[CLS]) not in g:
            die(f"spf:{prop} must have rdfs:domain spf:{CLS}")
        if (NS[prop], RDFS.range, rng) not in g:
            die(f"spf:{prop} must have rdfs:range {local(rng)}")

    require(FROM_ACTIVITY, OWL.ObjectProperty, CLS, NS["Activity"])
    require(TO_MILESTONE, OWL.ObjectProperty, CLS, NS["Milestone"])
    require(WEIGHT, OWL.DatatypeProperty, CLS, XSD.integer)


def load_graph(paths):
    g = Graph()
    for p in paths:
        try:
            g.parse(str(p), format="turtle")
        except Exception as e:
            die(f"could not parse {p}: {e}")
    return g


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--deliverables-ttl", type=Path, default=DEFAULT_DELIVERABLES_TTL)
    ap.add_argument("--activities-ttl", type=Path, default=DEFAULT_ACTIVITIES_TTL)
    ap.add_argument("--milestones-ttl", type=Path, default=DEFAULT_MILESTONES_TTL)
    args = ap.parse_args()

    for p in (args.schema, args.deliverables_ttl, args.activities_ttl, args.milestones_ttl):
        if not p.exists():
            die(f"input not found: {p}")

    ns = read_namespace(args.schema)
    bind_schema(args.schema, ns)
    NS = Namespace(ns)

    deliv_g = load_graph([args.deliverables_ttl])
    act_g = load_graph([args.activities_ttl])
    mile_g = load_graph([args.milestones_ttl])

    # Valid link targets (owned truth in the built sibling A-Box files).
    activity_ids = {s for s in act_g.subjects(RDF.type, NS["Activity"])}
    milestone_ids = {s for s in mile_g.subjects(RDF.type, NS["Milestone"])}
    if not activity_ids:
        die(f"no spf:Activity individuals in {args.activities_ttl}")
    if not milestone_ids:
        die(f"no spf:Milestone individuals in {args.milestones_ttl}")

    # Identify (and exclude) the aggregate milestone by its label. Ambiguity dies.
    aggregates = {m for m in milestone_ids
                  if AGG_LABEL in {str(o) for o in mile_g.objects(m, RDFS.label)}}
    if len(aggregates) > 1:
        die(f"more than one milestone is labelled '{AGG_LABEL}': "
            f"{sorted(local(a) for a in aggregates)}")

    # The owned edges.
    marks = {}     # deliverable -> set(milestone)
    for d, _, m in deliv_g.triples((None, NS[MARKS], None)):
        marks.setdefault(d, set()).add(m)
    reqact = {}    # deliverable -> set(activity)
    for d, _, a in deliv_g.triples((None, NS[REQUIRES], None)):
        reqact.setdefault(d, set()).add(a)
    if not marks:
        die(f"no spf:{MARKS} edges in {args.deliverables_ttl} (input drained or drifted?)")
    if not reqact:
        die(f"no spf:{REQUIRES} edges in {args.deliverables_ttl} (input drained or drifted?)")

    # Referential integrity: every edge target must be a typed individual in its
    # sibling file, so a weight can never be computed over a dangling reference.
    for d, ms in marks.items():
        for m in ms:
            if m not in milestone_ids:
                die(f"spf:{MARKS} on spf:{local(d)} points at spf:{local(m)}, "
                    f"which is not a typed milestone in {args.milestones_ttl.name}")
    for d, acts in reqact.items():
        for a in acts:
            if a not in activity_ids:
                die(f"spf:{REQUIRES} on spf:{local(d)} points at spf:{local(a)}, "
                    f"which is not a typed activity in {args.activities_ttl.name}")

    # --- compute weights -------------------------------------------------------
    # weight(A, M) = # deliverables that mark M and require A, aggregate excluded.
    weight = {}    # (activity, milestone) -> int
    for d, ms in marks.items():
        acts = reqact.get(d, set())
        if not acts:
            continue
        for m in ms:
            if m in aggregates:
                continue
            for a in acts:
                weight[(a, m)] = weight.get((a, m), 0) + 1

    if not weight:
        die("no (activity, milestone) contributions computed (no deliverable both "
            "marks a non-aggregate milestone and requires an activity?)")

    # Contribution IRI per pair, collision-guarded.
    def bare(iri, prefix):
        loc = local(iri)
        return loc[len(prefix):] if loc.startswith(prefix) else loc

    nodes = []     # (contribution_local, activity, milestone, weight)
    seen = {}
    for (a, m), c in weight.items():
        cl = f"contribution-{bare(a, 'activity-')}-for-{bare(m, 'milestone-')}"
        if cl in seen:
            die(f"two (activity, milestone) pairs collide to one contribution IRI "
                f"'spf:{cl}': {seen[cl]} and {(local(a), local(m))}")
        seen[cl] = (local(a), local(m))
        nodes.append((cl, a, m, c))
    nodes.sort(key=lambda t: t[0])

    # --- emit Turtle (deterministic) -------------------------------------------
    out = []
    w = out.append
    w("# Skills and Practices Framework — milestone-contribution weights (A-Box)")
    w("#")
    w("# GENERATED FILE. Do not edit by hand. Rebuild with:")
    w("#   python tools/build_milestone_contributions.py")
    w("#")
    w("# DERIVED, materialized at build time (see docs/adr/0001 and docs/adr/0002).")
    w("# Each node measures how much one activity contributes to one milestone:")
    w("#   weight(A, M) = # of M's deliverables that require A")
    w("# computed purely from spf:deliverableMarksMilestone and")
    w("# spf:deliverableRequiresActivity (owned in deliverables.ttl). The weight")
    w("# ranks importance WITHIN a milestone; it is not comparable across milestones.")
    w(f'# The "{AGG_LABEL}" aggregate milestone is excluded. This increment covers')
    w("# activities; skills/practices/duties are later increments on the same shape.")
    w("#")
    w("# A recompute-and-diff gate (the test suite rebuilds this file and diffs it)")
    w("# holds every weight equal to the recomputed count, so it cannot drift.")
    w("")
    w(f"@prefix spf:  <{ns}> .")
    w("")
    w("#################################################################")
    w(f"#  Activity -> Milestone contributions ({len(nodes)} nodes, "
      f"weights {min(c for *_, c in nodes)}..{max(c for *_, c in nodes)})")
    w("#################################################################")
    for cl, a, m, c in nodes:
        w(f"spf:{cl} a spf:{CLS} ;")
        w(f"    spf:{FROM_ACTIVITY} spf:{local(a)} ;")
        w(f"    spf:{TO_MILESTONE} spf:{local(m)} ;")
        w(f"    spf:{WEIGHT} {c} .")
        w("")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(out) + "\n", encoding="utf-8")

    n_mile = len({m for _, _, m, _ in nodes})
    n_act = len({a for _, a, _, _ in nodes})
    print("OK — wrote " + str(args.out))
    print(f"  contributions:       {len(nodes)} (activity -> milestone)")
    print(f"  distinct milestones: {n_mile} (aggregate '{AGG_LABEL}' excluded: "
          f"{len(aggregates)} found)")
    print(f"  distinct activities: {n_act}")
    print(f"  weight range:        {min(c for *_, c in nodes)}..{max(c for *_, c in nodes)}")


if __name__ == "__main__":
    main()
