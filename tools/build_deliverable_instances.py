#!/usr/bin/env python3
"""
Generate data/deliverables.ttl (the Deliverable-class instance data, A-Box) from
the framework source CSV (upstream: techfleetworks/skills-and-practices-framework):
  deliverables.csv -> 108 deliverables, their description + two explainer prose
                      fields (why it matters, how it relates to other
                      deliverables), learn-more, and the activities each requires
                      ("Required Activities").

References the schema (ontology/spf-ontology.ttl) by namespace (read_namespace).

Single-source discipline is the whole point of this class, and it is ENFORCED
here, not trusted:

  * The one OWNED link is deliverable -> activity ("Required Activities"),
    written once from the deliverable side; the reverse (activityRequiredByDeliverable)
    is free via owl:inverseOf.

  * A deliverable's required SKILLS and involved PRACTICES are NOT written here.
    They are DERIVED by property chain in the schema:
        deliverableRequiresSkill   <= deliverableRequiresActivity o activityRequiresSkill
        deliverableInvolvesPractice<= deliverableRequiresActivity o activityInvolvesPractice
    i.e. a deliverable requires the skills/practices of the activities it
    requires. Storing them again would be a second copy that could drift.

Fail-closed checks run before anything is written (exit non-zero, write nothing):
  1. required prose: name, description, and the two explainer fields non-empty.
  2. a learn-more URL is present for every deliverable.
  3. slug uniqueness: no two deliverable names collapse to the same slug.
  4. referential integrity: every "Required Activities" value resolves to an
     Activity individual in data/activities.ttl, and every "Required Skills" /
     "Required Practices" value resolves to a Skill / Practice individual. An
     unresolvable value (a typo or a renamed term) stops the build rather than
     being silently dropped from the gate below.
  5. MIRROR check: the deliverable->activity pairs from deliverables.csv
     ("Required Activities") are exactly the pairs from activities.csv
     ("Associated Deliverables"). The two sides must agree (241/241 today); a
     disagreement means the owned fact has two stories, so we stop.
  6. DERIVATION-FAITHFULNESS check (the single-source gate): for every
     deliverable, the source "Required Skills" column equals the union over its
     required activities of activityRequiresSkill (read from data/activities.ttl),
     and "Required Practices" equals the union of activityInvolvesPractice.
     Because check 4 has already rejected any unresolvable value, this holds for
     EVERY value (no filtering), so the property chain reproduces the source
     rollup exactly and dropping the stored columns loses nothing. Any mismatch
     stops the build.

Run:  python tools/build_deliverable_instances.py
"""
import argparse
import csv
import re
import sys
from pathlib import Path

from rdflib import Graph, Namespace, RDF

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
SRC_DIR = Path(r"C:/Users/morga/OneDrive/Documents/Skills and Practices Framework")
DEFAULT_DELIVERABLES = SRC_DIR / "deliverables.csv"
DEFAULT_ACTIVITIES_CSV = SRC_DIR / "activities.csv"
DEFAULT_ACTIVITIES_TTL = REPO_ROOT / "data" / "activities.ttl"
DEFAULT_SKILLS_TTL = REPO_ROOT / "data" / "skills.ttl"
DEFAULT_PRACTICES_TTL = REPO_ROOT / "data" / "practices.ttl"
DEFAULT_MILESTONES_CSV = SRC_DIR / "milestones.csv"
DEFAULT_MILESTONES_TTL = REPO_ROOT / "data" / "milestones.ttl"
DEFAULT_SCHEMA = REPO_ROOT / "ontology" / "spf-ontology.ttl"
DEFAULT_OUT = REPO_ROOT / "data" / "deliverables.ttl"

# The namespace has ONE owner: the schema's '@prefix spf:' line (read_namespace).
NAMECOL = "Deliverable Name"
ACT_COL = "Required Activities"
SKILLS_COL = "Required Skills for the Deliverable"
PRACTICES_COL = "Required Practices for the Deliverable"
LEARN_COL = "Where Can I Learn More?"
# Cross-class link: deliverable -> milestone. The deliverable side OWNS the fact
# ("Project Milestone Where It's Delivered"); the reverse (spf:milestoneMarkedBy)
# is free via owl:inverseOf and is NOT stored. The milestone side of the source
# ("All Deliverables In the Milestone" in milestones.csv) is used only to MIRROR-
# check this owned link, never written.
MILE_COL = "Project Milestone Where It's Delivered"
MILE_NAMECOL = "Milestone Name"
MILE_REV_COL = "All Deliverables In the Milestone"

# (csv column, predicate) for the prose fields; description reuses rdfs:comment.
PROSE = [
    ("Deliverable Description", "rdfs:comment"),
    ("Why Is This Deliverable Important?", "spf:deliverableImportance"),
    ("How Does This Deliverable Relate to Other Deliverables?", "spf:deliverableRelationToDeliverables"),
]


def die(msg):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(1)


def read_namespace(schema_path):
    """Single owner of the namespace: the schema's '@prefix spf:' line. Derive it, never hardcode."""
    m = re.search(r"@prefix\s+spf:\s+<([^>]+)>", schema_path.read_text(encoding="utf-8"))
    if not m:
        die(f"no '@prefix spf:' line found in schema {schema_path}")
    return m.group(1)


def slug(name):
    s = name.strip().lower()
    s = s.replace("&", " and ")
    s = re.sub(r"[^a-z0-9]+", "-", s)
    return s.strip("-")


def ws(text):
    return re.sub(r"\s+", " ", (text or "").strip())


def ttl_str(text):
    return (text.replace("\\", "\\\\").replace('"', '\\"')
                .replace("\n", "\\n").replace("\r", "").replace("\t", "\\t"))


def split_list(cell):
    return [p.strip() for p in (cell or "").split(",") if p.strip()]


def parse_learn_more(cell):
    cell = ws(cell)
    m = re.search(r"(https?://\S+)", cell)
    if not m:
        return (None, None)
    url = m.group(1).rstrip(".,);")
    label = cell[:m.start()].rstrip(" :,-").strip()
    return (label or url, url)


def read_csv_rows(path, namecol):
    for enc in ("utf-8-sig", "cp1252"):
        try:
            with open(path, encoding=enc, newline="") as f:
                return [r for r in csv.DictReader(f) if (r.get(namecol) or "").strip()], enc
        except UnicodeDecodeError:
            continue
    die(f"could not decode {path} as utf-8 or cp1252")


def local(iri):
    """Local name after '#': spf:skill-foo -> 'skill-foo'."""
    return str(iri).rsplit("#", 1)[-1]


def load_links_and_vocab(activities_ttl, skills_ttl, practices_ttl, ns):
    """Read, from the BUILT sibling A-Box files (the owned truth the property
    chain runs over), the per-activity skill/practice sets and the valid
    Activity/Skill/Practice individuals. rdflib parse (not line-regex), so a
    reformat of those files cannot silently shrink the vocabulary. Returns
    (act_skills, act_pracs, activity_locals, skill_slugs, prac_slugs); the first
    two are keyed by activity local name ('activity-foo'); the slug sets hold the
    bare slug ('psychological-safety')."""
    g = Graph()
    for f in (activities_ttl, skills_ttl, practices_ttl):
        g.parse(str(f), format="turtle")
    NS = Namespace(ns)
    act_skills, act_pracs = {}, {}
    for a, _, s in g.triples((None, NS.activityRequiresSkill, None)):
        act_skills.setdefault(local(a), set()).add(local(s))
    for a, _, p in g.triples((None, NS.activityInvolvesPractice, None)):
        act_pracs.setdefault(local(a), set()).add(local(p))
    activity_locals = {local(s) for s in g.subjects(RDF.type, NS.Activity)}
    skill_slugs = {local(s).split("skill-", 1)[-1] for s in g.subjects(RDF.type, NS.Skill)}
    prac_slugs = {local(s).split("practice-", 1)[-1] for s in g.subjects(RDF.type, NS.Practice)}
    for nm, st, src in (("Activity", activity_locals, activities_ttl),
                        ("Skill", skill_slugs, skills_ttl),
                        ("Practice", prac_slugs, practices_ttl)):
        if not st:
            die(f"no spf:{nm} individuals found in {src}")
    return act_skills, act_pracs, activity_locals, skill_slugs, prac_slugs


def load_milestones(milestones_ttl, ns):
    """Valid link targets for deliverable -> milestone: the Milestone individuals
    in the BUILT data/milestones.ttl (the owned truth), read by rdflib parse so a
    reformat cannot silently shrink the set. Returns the local names
    ('milestone-foo'), which includes the 'All Milestones' aggregate, itself a
    first-class Milestone a deliverable may mark."""
    g = Graph()
    g.parse(str(milestones_ttl), format="turtle")
    NS = Namespace(ns)
    locals_ = {local(s) for s in g.subjects(RDF.type, NS.Milestone)}
    if not locals_:
        die(f"no spf:Milestone individuals found in {milestones_ttl}")
    return locals_


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--deliverables-csv", type=Path, default=DEFAULT_DELIVERABLES)
    ap.add_argument("--activities-csv", type=Path, default=DEFAULT_ACTIVITIES_CSV)
    ap.add_argument("--activities-ttl", type=Path, default=DEFAULT_ACTIVITIES_TTL)
    ap.add_argument("--skills-ttl", type=Path, default=DEFAULT_SKILLS_TTL)
    ap.add_argument("--practices-ttl", type=Path, default=DEFAULT_PRACTICES_TTL)
    ap.add_argument("--milestones-csv", type=Path, default=DEFAULT_MILESTONES_CSV)
    ap.add_argument("--milestones-ttl", type=Path, default=DEFAULT_MILESTONES_TTL)
    ap.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()

    for p in (args.deliverables_csv, args.activities_csv, args.activities_ttl,
              args.skills_ttl, args.practices_ttl, args.milestones_csv,
              args.milestones_ttl, args.schema):
        if not p.exists():
            die(f"input not found: {p}")

    ns = read_namespace(args.schema)
    deliverables, enc = read_csv_rows(args.deliverables_csv, NAMECOL)
    if not deliverables:
        die("no deliverables found in source")
    activities_csv, _ = read_csv_rows(args.activities_csv, "Activity Name")

    # From the built sibling A-Box files: per-activity skill/practice sets (the
    # chain's inputs) and the valid Activity/Skill/Practice individuals.
    (act_skills, act_pracs, activity_locals,
     skill_slugs, prac_slugs) = load_links_and_vocab(
        args.activities_ttl, args.skills_ttl, args.practices_ttl, ns)

    # Valid milestone link targets (the owned truth in data/milestones.ttl).
    milestone_locals = load_milestones(args.milestones_ttl, ns)
    milestones_csv, _ = read_csv_rows(args.milestones_csv, MILE_NAMECOL)

    missing_prose, missing_url = [], []
    seen_slug = {}
    act_total = 0
    mile_total = 0

    # --- per-row validation: prose, learn-more, slug, activity + milestone resolution ---
    for d in deliverables:
        name = ws(d[NAMECOL])
        sl = slug(name)
        if sl in seen_slug and seen_slug[sl] != name:
            die(f"slug collision: '{name}' and '{seen_slug[sl]}' both -> spf:deliverable-{sl}")
        seen_slug[sl] = name
        for col, _prop in PROSE:
            if not ws(d.get(col)):
                missing_prose.append(f"{name}: empty '{col}'")
        _lab, url = parse_learn_more(d.get(LEARN_COL))
        if not url:
            missing_url.append(name)
        acts = split_list(d.get(ACT_COL))
        if not acts:
            die(f"deliverable '{name}' has no Required Activities")
        for an in acts:
            if f"activity-{slug(ws(an))}" not in activity_locals:
                die(f"deliverable '{name}' requires unknown activity '{ws(an)}'")
            act_total += 1
        miles = split_list(d.get(MILE_COL))
        if not miles:
            die(f"deliverable '{name}' has no Project Milestone Where It's Delivered")
        for mn in miles:
            if f"milestone-{slug(ws(mn))}" not in milestone_locals:
                die(f"deliverable '{name}' marks unknown milestone '{ws(mn)}'")
            mile_total += 1
        # referential integrity for the derivation inputs: an unresolvable source
        # skill/practice would be silently dropped from gate 6's comparison, so
        # reject it here instead (these columns are not emitted, but the gate's
        # "reproduces the source rollup exactly" claim must hold for every value).
        for sk in split_list(d.get(SKILLS_COL)):
            if slug(ws(sk)) not in skill_slugs:
                die(f"deliverable '{name}' lists unknown skill '{ws(sk)}'")
        for pn in split_list(d.get(PRACTICES_COL)):
            if slug(ws(pn)) not in prac_slugs:
                die(f"deliverable '{name}' lists unknown practice '{ws(pn)}'")

    if missing_prose:
        die("missing prose fields: " + "; ".join(missing_prose))
    if missing_url:
        die("missing learn-more URL for: " + ", ".join(missing_url))

    # --- gate 5: MIRROR. deliverable<->activity pairs agree on both sides. ---
    pairs_deliv = {(slug(ws(d[NAMECOL])), slug(ws(a)))
                   for d in deliverables for a in split_list(d.get(ACT_COL))}
    pairs_act = {(slug(ws(dn)), slug(ws(a["Activity Name"])))
                 for a in activities_csv for dn in split_list(a.get("Associated Deliverables"))}
    only_d = pairs_deliv - pairs_act
    only_a = pairs_act - pairs_deliv
    if only_d or only_a:
        die(f"MIRROR mismatch: {len(only_d)} pair(s) only on the deliverable side, "
            f"{len(only_a)} only on the activity side. The owned link has two stories. "
            f"examples deliv-only={sorted(only_d)[:3]} act-only={sorted(only_a)[:3]}")

    # --- gate 5b: MILESTONE MIRROR. deliverable<->milestone pairs agree on both sides. ---
    # The owned deliverable->milestone link (from the deliverable's "Project
    # Milestone Where It's Delivered") must match the milestone side's "All
    # Deliverables In the Milestone" exactly; a disagreement means the owned fact
    # has two stories, so we stop rather than write a half-sourced link.
    mpairs_deliv = {(slug(ws(d[NAMECOL])), slug(ws(m)))
                    for d in deliverables for m in split_list(d.get(MILE_COL))}
    mpairs_mile = {(slug(ws(dn)), slug(ws(m[MILE_NAMECOL])))
                   for m in milestones_csv for dn in split_list(m.get(MILE_REV_COL))}
    only_md = mpairs_deliv - mpairs_mile
    only_mm = mpairs_mile - mpairs_deliv
    if only_md or only_mm:
        die(f"MILESTONE MIRROR mismatch: {len(only_md)} pair(s) only on the deliverable side, "
            f"{len(only_mm)} only on the milestone side. The owned link has two stories. "
            f"examples deliv-only={sorted(only_md)[:3]} mile-only={sorted(only_mm)[:3]}")

    # --- gate 6: DERIVATION FAITHFULNESS. stored skills/practices == union from activities. ---
    mism = []
    for d in deliverables:
        name = ws(d[NAMECOL])
        acts = [f"activity-{slug(ws(a))}" for a in split_list(d.get(ACT_COL))]
        der_sk, der_pr = set(), set()
        for a in acts:
            der_sk |= act_skills.get(a, set())
            der_pr |= act_pracs.get(a, set())
        # no filtering: check 4 has already rejected any unresolvable value.
        stored_sk = {f"skill-{slug(ws(v))}" for v in split_list(d.get(SKILLS_COL))}
        stored_pr = {f"practice-{slug(ws(v))}" for v in split_list(d.get(PRACTICES_COL))}
        if stored_sk != der_sk:
            mism.append(f"{name}: skills stored\\{{derived}}={sorted(stored_sk - der_sk)[:4]} "
                        f"derived\\{{stored}}={sorted(der_sk - stored_sk)[:4]}")
        if stored_pr != der_pr:
            mism.append(f"{name}: practices stored\\{{derived}}={sorted(stored_pr - der_pr)[:4]} "
                        f"derived\\{{stored}}={sorted(der_pr - stored_pr)[:4]}")
    if mism:
        print("DERIVATION-FAITHFULNESS CHECK FAILED "
              "(property chain would not reproduce the source rollup):", file=sys.stderr)
        for m in mism[:20]:
            print("  - " + m, file=sys.stderr)
        die(f"{len(mism)} deliverable(s) where stored skills/practices != union from activities")

    # --- learn-more sources (one label per URL) ---
    url_label = {}
    for d in deliverables:
        label, url = parse_learn_more(d.get(LEARN_COL))
        if url and url not in url_label:
            url_label[url] = label

    # --- emit Turtle ---
    out = []
    w = out.append
    w("# Skills and Practices Framework — Deliverable-class instance data (A-Box)")
    w("#")
    w("# GENERATED FILE. Do not edit by hand. Rebuild with:")
    w("#   python tools/build_deliverable_instances.py")
    w("# Source: deliverables.csv (framework data). References the schema by namespace.")
    w("#")
    w("# Single source: the one OWNED link is deliverable -> activity")
    w("# (spf:deliverableRequiresActivity), written once here; the reverse is free")
    w("# via owl:inverseOf. A deliverable's required SKILLS and involved PRACTICES")
    w("# are NOT stored: they are derived by property chain in the schema from the")
    w("# activities the deliverable requires, so there is no second copy to drift.")
    w("# (The build fails closed unless the source 'Required Skills'/'Required")
    w("# Practices' columns equal exactly that derived union.)")
    w("# Cross-class link deliverable -> milestone (spf:deliverableMarksMilestone) is")
    w("# OWNED here from the deliverable's 'Project Milestone Where It's Delivered';")
    w("# the reverse (spf:milestoneMarkedBy) is free via owl:inverseOf and not stored.")
    w("# The remaining cross-class links (workshop, owning duty, company/project type,")
    w("# hand-off story arc) are DEFERRED and will be wired from those classes.")
    w("")
    w(f"@prefix spf:  <{ns}> .")
    w("@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .")
    w("@prefix owl:  <http://www.w3.org/2002/07/owl#> .")
    w("")

    if url_label:
        w("#################################################################")
        w("#  Learn-more sources — each labelled once; everything points here")
        w("#################################################################")
        for url in sorted(url_label):
            w(f'<{url}> rdfs:label "{ttl_str(url_label[url])}"@en .')
        w("")

    w("#################################################################")
    w(f"#  Deliverables ({len(deliverables)})")
    w("#################################################################")
    for d in deliverables:
        name = ws(d[NAMECOL])
        iri = f"spf:deliverable-{slug(name)}"
        _lab, url = parse_learn_more(d.get(LEARN_COL))
        acts = [f"spf:activity-{slug(ws(a))}" for a in split_list(d.get(ACT_COL))]
        # de-dup while keeping a stable (sorted) order
        acts = sorted(dict.fromkeys(acts))
        miles = sorted(dict.fromkeys(
            f"spf:milestone-{slug(ws(m))}" for m in split_list(d.get(MILE_COL))))

        lines = [f"{iri} a spf:Deliverable ;",
                 f'    rdfs:label "{ttl_str(name)}"@en ;']
        for col, prop in PROSE:
            lines.append(f'    {prop} "{ttl_str(ws(d.get(col)))}"@en ;')
        lines.append(f"    spf:deliverableRequiresActivity {' , '.join(acts)} ;")
        lines.append(f"    spf:deliverableMarksMilestone {' , '.join(miles)} ;")
        lines.append(f"    rdfs:seeAlso <{url}> .")
        out.extend(lines)
        w("")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(out) + "\n", encoding="utf-8")

    print("OK — wrote " + str(args.out) + f" (source read as {enc})")
    print(f"  deliverables:            {len(deliverables)}")
    print(f"  requires-activity links: {act_total} (deliverable -> activity, all resolve)")
    print(f"  marks-milestone links:   {mile_total} (deliverable -> milestone, all resolve)")
    print(f"  mirror check:            {len(pairs_deliv)} activity pairs agree on both sides")
    print(f"  milestone mirror:        {len(mpairs_deliv)} milestone pairs agree on both sides")
    print(f"  derivation gate:         skills & practices == union from activities, 108/108")
    print(f"  learn-more sources:      {len(url_label)}")
    print(f"  prose fields:            {len(deliverables) * len(PROSE)} non-empty")


if __name__ == "__main__":
    main()
