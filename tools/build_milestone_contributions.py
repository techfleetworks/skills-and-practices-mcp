#!/usr/bin/env python3
"""
Build the milestone-contribution weights (data/milestone-contributions.ttl): the
G2 serving-layer weights (see docs/adr/0001 for the measure, docs/adr/0002 for the
reified-node carrier, and docs/adr/0003 for this skill/practice/duty increment).

A MilestoneContribution is a measured, DERIVED fact. For a contributing thing E and a
milestone M, its weight is the count of distinct deliverables of M whose owned
dependency set includes E (ADR-0001). Four kinds are built, each a pure function of
edges already in the built graph:

    ACTIVITY  weight(A, M) = | { D : D marksMilestone M and D requiresActivity A } |
    SKILL     weight(S, M) = | { D : D marksMilestone M and some A with
                                      D requiresActivity A and A requiresSkill S } |
    PRACTICE  weight(P, M) = | { D : D marksMilestone M and some A with
                                      D requiresActivity A and A involvesPractice P } |
    DUTY      weight(Dt, M) = | { D : D marksMilestone M and Dt responsibleFor D } |

The skill and practice weights are the stored realisation of the derived
spf:deliverableRequiresSkill / spf:deliverableInvolvesPractice chains
(deliverableRequiresActivity composed with activityRequiresSkill / activityInvolves-
Practice). A deliverable that reaches a skill or practice through several of its
activities counts ONCE: the measure is distinct deliverables (ADR-0001), so each
deliverable's dependency set is unioned per kind before counting. A higher weight
means more of the milestone's work depends on the thing; the number ranks importance
WITHIN one milestone and is not comparable across milestones.

Nothing here is a new source fact: there is no new Baserow column. The weights are
MATERIALIZED at build time so the serving layer can answer Q4 ("the most important
activities, and the practices / duties / skills needed, for milestone M") as ranked
lookups, and they are held to the owned edges by a recompute-and-diff gate (the
generator is byte-deterministic; the test suite rebuilds it into a temp file and
diffs). A hand-edited weight cannot survive that gate.

Each weight is carried on a REIFIED node (spf:MilestoneContribution) rather than on an
edge, because a weight belongs to the (thing, milestone) PAIR. Each kind uses a
sibling spf:contributionFrom{Activity,Skill,Practice,Duty} on the same node shape.
Activity contribution IRIs keep their 0.31.0 form (contribution-<a>-for-<m>); the
three new kinds carry a kind tag (contribution-skill-<s>-for-<m>, ...-practice-...,
...-duty-...) so IRIs stay distinct across kinds (ADR-0003).

The spf:milestone-all-milestones aggregate is EXCLUDED (it is not a progress
milestone; its weights would conflate a global sum with a per-milestone rank),
consistent with how milestone ordering (0.18.0) excluded it.

Single source: the deliverable, activity, and duty edges remain the sole owners. This
file stores only derived counts, re-derivable at any time from those edges.

Fail-closed: a missing input, an unparsable schema or one missing the class or any
written property with the shape this generator depends on, a built graph with zero
edges of a kind this generator reads (a drained or drifted input), an edge whose
target is not a typed individual in the sibling A-Box file, an ambiguous aggregate
(more than one milestone labelled "All Milestones"), a kind that computes zero
contributions, or two (thing, milestone) pairs that collide to one contribution IRI
is an ERROR (exit 1) before anything is written. The one write happens only after
every check passes.

Run:  python tools/build_milestone_contributions.py
"""
import argparse
import re
import sys
from pathlib import Path

from rdflib import Graph, Namespace, OWL, RDF, RDFS, XSD

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
DEFAULT_SCHEMA = REPO_ROOT / "ontology" / "spf-ontology.ttl"
DEFAULT_OUT = REPO_ROOT / "data" / "milestone-contributions.ttl"
DEFAULT_DELIVERABLES_TTL = REPO_ROOT / "data" / "deliverables.ttl"
DEFAULT_ACTIVITIES_TTL = REPO_ROOT / "data" / "activities.ttl"
DEFAULT_MILESTONES_TTL = REPO_ROOT / "data" / "milestones.ttl"
DEFAULT_SKILLS_TTL = REPO_ROOT / "data" / "skills.ttl"
DEFAULT_PRACTICES_TTL = REPO_ROOT / "data" / "practices.ttl"
DEFAULT_DUTIES_TTL = REPO_ROOT / "data" / "duties.ttl"

CLS = "MilestoneContribution"
TO_MILESTONE = "contributionToMilestone"        # MilestoneContribution -> Milestone
WEIGHT = "contributionWeight"                   # MilestoneContribution -> xsd:integer

# The owned edges this generator composes (all stored in a sibling A-Box).
MARKS = "deliverableMarksMilestone"             # Deliverable -> Milestone  (deliverables.ttl)
REQ_ACTIVITY = "deliverableRequiresActivity"    # Deliverable -> Activity   (deliverables.ttl)
ACT_SKILL = "activityRequiresSkill"             # Activity    -> Skill      (activities.ttl)
ACT_PRACTICE = "activityInvolvesPractice"       # Activity    -> Practice   (activities.ttl)
DUTY_DELIV = "dutyResponsibleForDeliverable"    # Duty        -> Deliverable (duties.ttl)

# The four contribution kinds, each a sibling contributionFrom* property on the same
# node shape (ADR-0002/0003). `tag` is the IRI kind segment ("" keeps the 0.31.0
# activity IRIs untagged); `pref` is the target individual's IRI prefix.
KINDS = [
    dict(tag="",         prop="contributionFromActivity", cls="Activity", pref="activity"),
    dict(tag="skill",    prop="contributionFromSkill",    cls="Skill",    pref="skill"),
    dict(tag="practice", prop="contributionFromPractice", cls="Practice", pref="practice"),
    dict(tag="duty",     prop="contributionFromDuty",     cls="Duty",     pref="duty"),
]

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
    """Confirm the class and every written property exist with the SHAPE this
    generator depends on, read from the schema. Dies on drift."""
    NS = Namespace(ns)
    g = Graph()
    try:
        g.parse(data=schema_path.read_text(encoding="utf-8"), format="turtle")
    except Exception as e:
        die(f"could not parse schema {schema_path}: {e}")
    if (NS[CLS], RDF.type, OWL.Class) not in g:
        die(f"schema does not declare spf:{CLS} as an owl:Class")

    def require(prop, kind, rng):
        if (NS[prop], RDF.type, kind) not in g:
            die(f"schema does not declare spf:{prop} as {local(kind)}")
        if (NS[prop], RDF.type, OWL.FunctionalProperty) not in g:
            die(f"spf:{prop} must be an owl:FunctionalProperty")
        if (NS[prop], RDFS.domain, NS[CLS]) not in g:
            die(f"spf:{prop} must have rdfs:domain spf:{CLS}")
        if (NS[prop], RDFS.range, rng) not in g:
            die(f"spf:{prop} must have rdfs:range {local(rng)}")

    for k in KINDS:
        require(k["prop"], OWL.ObjectProperty, NS[k["cls"]])
    require(TO_MILESTONE, OWL.ObjectProperty, NS["Milestone"])
    require(WEIGHT, OWL.DatatypeProperty, XSD.integer)


def load_graph(path):
    g = Graph()
    try:
        g.parse(str(path), format="turtle")
    except Exception as e:
        die(f"could not parse {path}: {e}")
    return g


def edge_map(g, ns, pred):
    """subject -> set(object) for one predicate in a built A-Box."""
    m = {}
    for s, _, o in g.triples((None, Namespace(ns)[pred], None)):
        m.setdefault(s, set()).add(o)
    return m


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--deliverables-ttl", type=Path, default=DEFAULT_DELIVERABLES_TTL)
    ap.add_argument("--activities-ttl", type=Path, default=DEFAULT_ACTIVITIES_TTL)
    ap.add_argument("--milestones-ttl", type=Path, default=DEFAULT_MILESTONES_TTL)
    ap.add_argument("--skills-ttl", type=Path, default=DEFAULT_SKILLS_TTL)
    ap.add_argument("--practices-ttl", type=Path, default=DEFAULT_PRACTICES_TTL)
    ap.add_argument("--duties-ttl", type=Path, default=DEFAULT_DUTIES_TTL)
    args = ap.parse_args()

    inputs = (args.schema, args.deliverables_ttl, args.activities_ttl,
              args.milestones_ttl, args.skills_ttl, args.practices_ttl, args.duties_ttl)
    for p in inputs:
        if not p.exists():
            die(f"input not found: {p}")

    ns = read_namespace(args.schema)
    bind_schema(args.schema, ns)
    NS = Namespace(ns)

    deliv_g = load_graph(args.deliverables_ttl)
    act_g = load_graph(args.activities_ttl)
    mile_g = load_graph(args.milestones_ttl)
    skill_g = load_graph(args.skills_ttl)
    practice_g = load_graph(args.practices_ttl)
    duty_g = load_graph(args.duties_ttl)

    # Valid link targets (owned truth in the built sibling A-Box files).
    typed = {
        "Activity": set(act_g.subjects(RDF.type, NS["Activity"])),
        "Milestone": set(mile_g.subjects(RDF.type, NS["Milestone"])),
        "Skill": set(skill_g.subjects(RDF.type, NS["Skill"])),
        "Practice": set(practice_g.subjects(RDF.type, NS["Practice"])),
        "Duty": set(duty_g.subjects(RDF.type, NS["Duty"])),
        "Deliverable": set(deliv_g.subjects(RDF.type, NS["Deliverable"])),
    }
    for cls, ids in typed.items():
        if not ids:
            src = {"Activity": args.activities_ttl, "Milestone": args.milestones_ttl,
                   "Skill": args.skills_ttl, "Practice": args.practices_ttl,
                   "Duty": args.duties_ttl, "Deliverable": args.deliverables_ttl}[cls]
            die(f"no spf:{cls} individuals in {src}")

    # Identify (and exclude) the aggregate milestone by its label. Ambiguity dies.
    aggregates = {m for m in typed["Milestone"]
                  if AGG_LABEL in {str(o) for o in mile_g.objects(m, RDFS.label)}}
    if len(aggregates) > 1:
        die(f"more than one milestone is labelled '{AGG_LABEL}': "
            f"{sorted(local(a) for a in aggregates)}")

    # The owned composing edges.
    marks = edge_map(deliv_g, ns, MARKS)              # deliverable -> {milestone}
    reqact = edge_map(deliv_g, ns, REQ_ACTIVITY)      # deliverable -> {activity}
    act_skill = edge_map(act_g, ns, ACT_SKILL)        # activity    -> {skill}
    act_practice = edge_map(act_g, ns, ACT_PRACTICE)  # activity    -> {practice}
    duty_deliv = edge_map(duty_g, ns, DUTY_DELIV)     # duty        -> {deliverable}
    for m, src, name in [(marks, args.deliverables_ttl, MARKS),
                         (reqact, args.deliverables_ttl, REQ_ACTIVITY),
                         (act_skill, args.activities_ttl, ACT_SKILL),
                         (act_practice, args.activities_ttl, ACT_PRACTICE),
                         (duty_deliv, args.duties_ttl, DUTY_DELIV)]:
        if not m:
            die(f"no spf:{name} edges in {src.name} (input drained or drifted?)")

    # Referential integrity: every edge target must be a typed individual in its
    # sibling file, so a weight can never be computed over a dangling reference.
    def check_targets(emap, src_set, src_name, tgt_cls, pred, subj_cls=None):
        for s, objs in emap.items():
            if subj_cls and s not in typed[subj_cls]:
                die(f"spf:{pred} has subject spf:{local(s)}, which is not a typed "
                    f"{subj_cls.lower()} in {src_name}")
            for o in objs:
                if o not in typed[tgt_cls]:
                    die(f"spf:{pred} on spf:{local(s)} points at spf:{local(o)}, "
                        f"which is not a typed {tgt_cls.lower()} in {src_name}")

    check_targets(marks, typed["Milestone"], args.milestones_ttl.name, "Milestone", MARKS)
    check_targets(reqact, typed["Activity"], args.activities_ttl.name, "Activity", REQ_ACTIVITY)
    check_targets(act_skill, typed["Skill"], args.skills_ttl.name, "Skill", ACT_SKILL)
    check_targets(act_practice, typed["Practice"], args.practices_ttl.name, "Practice", ACT_PRACTICE)
    check_targets(duty_deliv, typed["Deliverable"], args.deliverables_ttl.name, "Deliverable",
                  DUTY_DELIV, subj_cls="Duty")

    # Invert duty -> deliverable so we can look up a deliverable's responsible duties.
    deliv_duty = {}       # deliverable -> {duty}
    for dt, delivs in duty_deliv.items():
        for d in delivs:
            deliv_duty.setdefault(d, set()).add(dt)

    # --- compute weights per kind ----------------------------------------------
    # weight(E, M) = # distinct deliverables that mark M (aggregate excluded) and
    # whose dependency set for E's kind contains E.
    weights = {k["prop"]: {} for k in KINDS}   # prop -> {(entity, milestone): count}
    for d, ms in marks.items():
        nonagg = [m for m in ms if m not in aggregates]
        if not nonagg:
            continue
        acts = reqact.get(d, set())
        skills = set().union(*(act_skill.get(a, set()) for a in acts)) if acts else set()
        practices = set().union(*(act_practice.get(a, set()) for a in acts)) if acts else set()
        duties = deliv_duty.get(d, set())
        deps = {
            "contributionFromActivity": acts,
            "contributionFromSkill": skills,
            "contributionFromPractice": practices,
            "contributionFromDuty": duties,
        }
        for prop, entities in deps.items():
            wmap = weights[prop]
            for e in entities:
                for m in nonagg:
                    wmap[(e, m)] = wmap.get((e, m), 0) + 1

    for k in KINDS:
        if not weights[k["prop"]]:
            die(f"no ({k['cls'].lower()}, milestone) contributions computed for "
                f"spf:{k['prop']} (no deliverable both marks a non-aggregate milestone "
                f"and depends on a {k['cls'].lower()}?)")

    # Contribution IRI per (kind, entity, milestone), collision-guarded across kinds.
    def bare(iri, prefix):
        loc = local(iri)
        return loc[len(prefix):] if loc.startswith(prefix) else loc

    sections = []     # (kind, [ (contribution_local, entity, milestone, weight) ])
    seen = {}
    for k in KINDS:
        tag = f"{k['tag']}-" if k["tag"] else ""
        kind_nodes = []
        for (e, m), c in weights[k["prop"]].items():
            cl = f"contribution-{tag}{bare(e, k['pref'] + '-')}-for-{bare(m, 'milestone-')}"
            if cl in seen:
                die(f"two (thing, milestone) pairs collide to one contribution IRI "
                    f"'spf:{cl}': {seen[cl]} and {(local(e), local(m))}")
            seen[cl] = (local(e), local(m))
            kind_nodes.append((cl, e, m, c))
        kind_nodes.sort(key=lambda t: t[0])
        sections.append((k, kind_nodes))

    # --- emit Turtle (deterministic) -------------------------------------------
    out = []
    w = out.append
    w("# Skills and Practices Framework — milestone-contribution weights (A-Box)")
    w("#")
    w("# GENERATED FILE. Do not edit by hand. Rebuild with:")
    w("#   python tools/build_milestone_contributions.py")
    w("#")
    w("# DERIVED, materialized at build time (see docs/adr/0001, 0002, 0003).")
    w("# Each node measures how much one thing contributes to one milestone:")
    w("#   weight(E, M) = # of M's deliverables that depend on E")
    w("# for an activity (D requires it), a skill or practice (through D's activities),")
    w("# or a duty (the deliverables of M it is responsible for) — all computed purely")
    w("# from owned edges (deliverables.ttl, activities.ttl, duties.ttl). The weight")
    w("# ranks importance WITHIN a milestone; it is not comparable across milestones.")
    w(f'# The "{AGG_LABEL}" aggregate milestone is excluded.')
    w("#")
    w("# A recompute-and-diff gate (the test suite rebuilds this file and diffs it)")
    w("# holds every weight equal to the recomputed count, so it cannot drift.")
    w("")
    w(f"@prefix spf:  <{ns}> .")
    w("")
    for k, nodes in sections:
        lo = min(c for *_, c in nodes)
        hi = max(c for *_, c in nodes)
        w("#################################################################")
        w(f"#  {k['cls']} -> Milestone contributions ({len(nodes)} nodes, "
          f"weights {lo}..{hi})")
        w("#################################################################")
        for cl, e, m, c in nodes:
            w(f"spf:{cl} a spf:{CLS} ;")
            w(f"    spf:{k['prop']} spf:{local(e)} ;")
            w(f"    spf:{TO_MILESTONE} spf:{local(m)} ;")
            w(f"    spf:{WEIGHT} {c} .")
            w("")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(out) + "\n", encoding="utf-8")

    total = sum(len(nodes) for _, nodes in sections)
    print("OK — wrote " + str(args.out))
    print(f"  contributions:       {total} across {len(sections)} kinds "
          f"(aggregate '{AGG_LABEL}' excluded: {len(aggregates)} found)")
    for k, nodes in sections:
        n_mile = len({m for _, _, m, _ in nodes})
        n_ent = len({e for _, e, _, _ in nodes})
        lo = min(c for *_, c in nodes)
        hi = max(c for *_, c in nodes)
        print(f"  {k['cls']:<10} {len(nodes):>4} nodes, {n_ent} {k['cls'].lower()}(s) "
              f"-> {n_mile} milestones, weights {lo}..{hi}")


if __name__ == "__main__":
    main()
