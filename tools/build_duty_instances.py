#!/usr/bin/env python3
"""
Generate data/duties.ttl (the Duty-class instance data, A-Box) from the framework
source CSV (upstream: techfleetworks/skills-and-practices-framework):
  duties.csv -> 18 duties, their description + three explainer prose fields, a
                learn-more source, their RACI assignment of activities, the
                deliverables they are responsible for, and their two hand-picked
                skill lists.

References the schema (ontology/spf-ontology.ttl) by namespace (read_namespace).

Single-source discipline, enforced here:
  * OWNED links written once from the duty side:
      - "Responsible Tasks"  -> spf:dutyComprisesActivity   (a duty is made up of
        the activities it is responsible for; reuses the existing composition
        property rather than inventing a parallel "responsible" one)
      - "Accountable Tasks"  -> spf:dutyAccountableForActivity
      - "Consulted Tasks"    -> spf:dutyConsultedOnActivity
      - "Informed Tasks"     -> spf:dutyInformedOfActivity
      - "Responsible Deliverables" -> spf:dutyResponsibleForDeliverable
      - "Skills Required For the Duty" -> spf:dutyCoreSkill
      - "Foundational Skills"          -> spf:dutyFoundationalSkill
        (the two hand-picked skill lists; Duty is their single owner, and a job
        function's skill lists are derived from them through its duties)
    The inverses are free via owl:inverseOf.
  * A duty's required SKILLS and involved PRACTICES are NOT written here. They are
    DERIVED by property chain in the schema as the union over the activities the
    duty is Responsible/Accountable/Consulted for (not Informed):
        dutyRequiresSkill   <= {dutyComprisesActivity|dutyAccountableForActivity|
                                dutyConsultedOnActivity} o activityRequiresSkill
        dutyInvolvesPractice<= (same three) o activityInvolvesPractice
    The duty's own "Practices" column is superseded by this derivation, at the
    maintainer's direction, so it is not emitted. The two hand-picked skill
    lists are a different, shorter fact than the derived set, so they ARE stored
    (above) and sit beside the derived spf:dutyRequiresSkill.

Fail-closed checks run before anything is written (exit non-zero, write nothing):
  1. required prose: name, description, and the three explainer fields non-empty.
  2. a learn-more URL is present for every duty.
  3. slug uniqueness: no two duty names collapse to the same slug.
  4. referential integrity: every RACI activity resolves to an Activity individual
     in data/activities.ttl, every responsible deliverable to a Deliverable in
     data/deliverables.ttl, and every listed skill to a Skill in data/skills.ttl.
  5. no emptied link cell: every duty has at least one value in each of the seven
     link columns, so an emptied cell cannot silently drop a duty's list (and
     everything derived from it). A cell that merely lost some of its values is
     NOT detected here. The only cells allowed to be empty are
     the ones named in ALLOWED_EMPTY below, and an entry there that is no longer
     empty in the source also stops the build, so the list can only shrink.
  6. non-vacuous derivation: every duty derives >=1 skill via the property
     chains the schema declares for spf:dutyRequiresSkill, which catches a chain
     silently yielding nothing. The chains are read from the schema's own
     owl:propertyChainAxiom, not restated here; a missing or unreadable chain
     stops the build.
     Practices are intentionally NOT gated this way: one duty ("everyone")
     legitimately derives zero practices, so a zero there is not a defect.
  7. source shape: every consumed column is present in the CSV header, no row
     with data has a blank name, and no two rows share a slug.

A SOFT cross-check (reported, not gated): the duty-side "Responsible Deliverables"
pairs vs the deliverable-side "Duty Who Owns the Deliverable" column. They do not
mirror cleanly (~15% disagree), so the duty side is the single owner and the
disagreement is only reported.

Run:  python tools/build_duty_instances.py
"""
import argparse
import csv
import re
import sys
from pathlib import Path

from rdflib import Graph, Namespace, OWL, RDF

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
SRC_DIR = Path(r"C:/Users/morga/OneDrive/Documents/Skills and Practices Framework")
DEFAULT_DUTIES = SRC_DIR / "duties.csv"
DEFAULT_DELIVERABLES_CSV = SRC_DIR / "deliverables.csv"
DEFAULT_SKILLS_TTL = REPO_ROOT / "data" / "skills.ttl"
DEFAULT_ACTIVITIES_TTL = REPO_ROOT / "data" / "activities.ttl"
DEFAULT_DELIVERABLES_TTL = REPO_ROOT / "data" / "deliverables.ttl"
DEFAULT_SCHEMA = REPO_ROOT / "ontology" / "spf-ontology.ttl"
DEFAULT_OUT = REPO_ROOT / "data" / "duties.ttl"

NAMECOL = "Duty Name"
LEARN_COL = "Where Can I Learn More?"
OWN_COL = "Duty Who Owns the Deliverable"  # deliverable-side soft cross-check

# (csv column, predicate) for the prose fields; description reuses rdfs:comment.
PROSE = [
    ("Duty Description", "rdfs:comment"),
    ("What Does It Take for This Duty To Succeed?", "spf:dutySuccessFactors"),
    ("Why Is This Duty Important to Project Success?", "spf:dutyImportance"),
    ("You Might Enjoy This Duty If...", "spf:dutyEnjoyIf"),
]

# (csv column, predicate, target-kind) for the owned links.
LINKS = [
    ("Responsible Tasks", "spf:dutyComprisesActivity", "activity"),
    ("Accountable Tasks", "spf:dutyAccountableForActivity", "activity"),
    ("Consulted Tasks", "spf:dutyConsultedOnActivity", "activity"),
    ("Informed Tasks", "spf:dutyInformedOfActivity", "activity"),
    ("Responsible Deliverables", "spf:dutyResponsibleForDeliverable", "deliverable"),
    ("Skills Required For the Duty", "spf:dutyCoreSkill", "skill"),
    ("Foundational Skills", "spf:dutyFoundationalSkill", "skill"),
]

# Gate 5: the only link cells allowed to be empty, keyed by duty slug. The
# "everyone" duty is informed of nothing and has no hand-picked skill lists in
# the source. Any other empty link cell stops the build.
ALLOWED_EMPTY = {
    "everyone": {"Informed Tasks", "Skills Required For the Duty", "Foundational Skills"},
}


def die(msg):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(1)


def read_namespace(schema_path):
    m = re.search(r"@prefix\s+spf:\s+<([^>]+)>", schema_path.read_text(encoding="utf-8"))
    if not m:
        die(f"no '@prefix spf:' line found in schema {schema_path}")
    return m.group(1)


def slug(name):
    s = name.strip().lower().replace("&", " and ")
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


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
                rows = list(csv.DictReader(f))
        except UnicodeDecodeError:
            continue
        kept = []
        for i, r in enumerate(rows, start=2):
            if (r.get(namecol) or "").strip():
                kept.append(r)
            elif any((v or "").strip() for v in r.values() if isinstance(v, str)):
                die(f"{path} line {i}: row has data but a blank '{namecol}' (it would be dropped)")
        return kept, enc
    die(f"could not decode {path} as utf-8 or cp1252")


def local(iri):
    return str(iri).rsplit("#", 1)[-1]


def read_skill_chain_cols(schema_path, ns):
    """The source columns whose activities feed spf:dutyRequiresSkill, read from
    the schema's own owl:propertyChainAxiom so the schema stays the single owner
    of the derivation. Dies unless there is at least one chain and every chain is
    (an owned duty->activity link written here) o spf:activityRequiresSkill."""
    NS = Namespace(ns)
    g = Graph()
    g.parse(data=schema_path.read_text(encoding="utf-8"), format="turtle")
    owned = {prop.split(":", 1)[1]: col for col, prop, kind in LINKS if kind == "activity"}
    cols = []
    for lst in g.objects(NS.dutyRequiresSkill, OWL.propertyChainAxiom):
        links = tuple(local(x) for x in g.items(lst))
        if len(links) != 2 or links[0] not in owned or links[1] != "activityRequiresSkill":
            die(f"schema chain for spf:dutyRequiresSkill is not (an owned duty->activity "
                f"link) o activityRequiresSkill: {links}")
        cols.append(owned[links[0]])
    if not cols:
        die("schema declares no property chain for spf:dutyRequiresSkill")
    return sorted(cols)


def load_individuals(activities_ttl, deliverables_ttl, skills_ttl, ns):
    """Valid Activity, Deliverable, and Skill individuals, plus each activity's
    required skills, from the built A-Box files (rdflib, not line-regex). Returns
    (activity_locals, deliverable_locals, activity_skills, skill_locals). The
    three *_locals are sets of local names ('activity-foo', 'deliverable-bar',
    'skill-baz'); activity_skills maps an activity local name to the set of its
    required skill local names (used only to prove the duty skill-derivation is
    non-vacuous; nothing from it is written, so activities.ttl stays the single
    owner of activity->skill)."""
    g = Graph()
    for p in (activities_ttl, deliverables_ttl, skills_ttl):
        g.parse(data=Path(p).read_text(encoding="utf-8"), format="turtle")
    NS = Namespace(ns)
    skills = {local(s) for s in g.subjects(RDF.type, NS.Skill)}
    if not skills:
        die(f"no spf:Skill individuals found in {skills_ttl}")
    acts = {local(s) for s in g.subjects(RDF.type, NS.Activity)}
    delivs = {local(s) for s in g.subjects(RDF.type, NS.Deliverable)}
    if not acts:
        die(f"no spf:Activity individuals found in {activities_ttl}")
    if not delivs:
        die(f"no spf:Deliverable individuals found in {deliverables_ttl}")
    act_skills = {}
    for a, _p, s in g.triples((None, NS.activityRequiresSkill, None)):
        act_skills.setdefault(local(a), set()).add(local(s))
    if not act_skills:
        die(f"no spf:activityRequiresSkill triples found in {activities_ttl}")
    return acts, delivs, act_skills, skills


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--duties-csv", type=Path, default=DEFAULT_DUTIES)
    ap.add_argument("--deliverables-csv", type=Path, default=DEFAULT_DELIVERABLES_CSV)
    ap.add_argument("--activities-ttl", type=Path, default=DEFAULT_ACTIVITIES_TTL)
    ap.add_argument("--skills-ttl", type=Path, default=DEFAULT_SKILLS_TTL)
    ap.add_argument("--deliverables-ttl", type=Path, default=DEFAULT_DELIVERABLES_TTL)
    ap.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()

    for p in (args.duties_csv, args.deliverables_csv, args.activities_ttl,
              args.deliverables_ttl, args.skills_ttl, args.schema):
        if not p.exists():
            die(f"input not found: {p}")

    ns = read_namespace(args.schema)
    duties, enc = read_csv_rows(args.duties_csv, NAMECOL)
    if not duties:
        die("no duties found in source")
    consumed = ([NAMECOL, LEARN_COL] + [c for c, _ in PROSE] + [c for c, _, _ in LINKS])
    absent = [c for c in consumed if c not in duties[0]]
    if absent:
        die("source is missing consumed column(s) (renamed or removed?): " + ", ".join(absent))
    activity_locals, deliverable_locals, activity_skills, skill_locals = load_individuals(
        args.activities_ttl, args.deliverables_ttl, args.skills_ttl, ns)
    valid = {"activity": activity_locals, "deliverable": deliverable_locals, "skill": skill_locals}

    def resolves(val, kind):
        return f"{kind}-{slug(val)}" in valid[kind]

    # The RACI columns whose activities feed the dutyRequiresSkill chains, as the
    # schema declares them (today Responsible, Accountable, and Consulted).
    skill_chain_cols = read_skill_chain_cols(args.schema, ns)

    missing_prose, missing_url = [], []
    empty_cells, stale_allowed, no_derived_skill, derived_sizes = [], [], [], []
    seen_slug = {}
    refs_checked = 0   # raw references validated (may include within-cell duplicates)
    emitted_links = 0  # distinct link triples actually written

    for d in duties:
        name = ws(d[NAMECOL])
        sl = slug(name)
        if not sl:
            die(f"duty name '{name}' produces an empty slug")
        if sl in seen_slug:
            die(f"duplicate duty: '{name}' and '{seen_slug[sl]}' both -> spf:duty-{sl}")
        seen_slug[sl] = name
        for col, _prop in PROSE:
            if not ws(d.get(col)):
                missing_prose.append(f"{name}: empty '{col}'")
        _lab, url = parse_learn_more(d.get(LEARN_COL))
        if not url:
            missing_url.append(name)
        for col, _prop, kind in LINKS:
            vals = split_list(d.get(col))
            allowed_empty = col in ALLOWED_EMPTY.get(sl, ())
            if not vals and not allowed_empty:
                empty_cells.append(f"{name}: '{col}'")
            if vals and allowed_empty:
                stale_allowed.append(f"{name}: '{col}'")
            for v in vals:
                if not resolves(v, kind):
                    die(f"duty '{name}' column '{col}' references unknown {kind} '{ws(v)}'")
                refs_checked += 1
            emitted_links += len({slug(v) for v in vals})

        # (6) a duty must derive >=1 skill via the Responsible/Accountable/
        # Consulted property chain.
        rac_acts = {slug(v) for col in skill_chain_cols for v in split_list(d.get(col))}
        derived_skills = set()
        for a in rac_acts:
            derived_skills |= activity_skills.get(f"activity-{a}", set())
        derived_sizes.append(len(derived_skills))
        if not derived_skills:
            no_derived_skill.append(name)

    if missing_prose:
        die("missing prose fields: " + "; ".join(missing_prose))
    if missing_url:
        die("missing learn-more URL for: " + ", ".join(missing_url))
    if empty_cells:
        die("empty link cell (each duty needs >=1 value, or an "
            "ALLOWED_EMPTY entry): " + "; ".join(empty_cells))
    unknown_allowed = sorted(set(ALLOWED_EMPTY) - set(seen_slug))
    if stale_allowed or unknown_allowed:
        die("ALLOWED_EMPTY is stale, remove the entry: "
            + "; ".join(stale_allowed + [f"no duty '{u}'" for u in unknown_allowed]))
    if no_derived_skill:
        die("duties that derive zero skills over the schema's dutyRequiresSkill "
            f"chains ({', '.join(skill_chain_cols)}): "
            + ", ".join(no_derived_skill))

    # --- SOFT cross-check (reported, not gated): duty-side vs deliverable-side ---
    deliverables_csv, _ = read_csv_rows(args.deliverables_csv, "Deliverable Name")
    duty_slugs = {slug(ws(d[NAMECOL])) for d in duties}
    pairs_duty = {(slug(ws(d[NAMECOL])), slug(v))
                  for d in duties for v in split_list(d.get("Responsible Deliverables"))}
    pairs_deliv = {(slug(dn), slug(dl["Deliverable Name"]))
                   for dl in deliverables_csv
                   for dn in split_list(dl.get(OWN_COL)) if slug(dn) in duty_slugs}
    agree = len(pairs_duty & pairs_deliv)
    only_duty = len(pairs_duty - pairs_deliv)
    only_deliv = len(pairs_deliv - pairs_duty)

    # --- learn-more sources (one label per URL) ---
    url_label = {}
    for d in duties:
        label, url = parse_learn_more(d.get(LEARN_COL))
        if url and url not in url_label:
            url_label[url] = label

    # --- emit Turtle ---
    out = []
    w = out.append
    w("# Skills and Practices Framework — Duty-class instance data (A-Box)")
    w("#")
    w("# GENERATED FILE. Do not edit by hand. Rebuild with:")
    w("#   python tools/build_duty_instances.py")
    w("# Source: duties.csv (framework data). References the schema by namespace.")
    w("#")
    w("# Single source: owned links (RACI activities, responsible deliverables, and the")
    w("# two hand-picked skill lists) are written once from the duty side; inverses are")
    w("# free via owl:inverseOf. A duty's derived required SKILLS (dutyRequiresSkill)")
    w("# and involved PRACTICES are NOT stored: they are derived by property chain from")
    w("# the activities the duty is Responsible/Accountable/Consulted for. Cross-class links (tools, methodologies,")
    w("# workshops, milestones, team function, job function, duty<->duty, career")
    w("# transitions) are DEFERRED and will be wired from those classes.")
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
    w(f"#  Duties ({len(duties)})")
    w("#################################################################")
    for d in duties:
        name = ws(d[NAMECOL])
        iri = f"spf:duty-{slug(name)}"
        _lab, url = parse_learn_more(d.get(LEARN_COL))
        lines = [f"{iri} a spf:Duty ;",
                 f'    rdfs:label "{ttl_str(name)}"@en ;']
        for col, prop in PROSE:
            lines.append(f'    {prop} "{ttl_str(ws(d.get(col)))}"@en ;')
        for col, prop, kind in LINKS:
            items = sorted(dict.fromkeys(f"spf:{kind}-{slug(v)}" for v in split_list(d.get(col))))
            if items:
                lines.append(f"    {prop} {' , '.join(items)} ;")
        lines.append(f"    rdfs:seeAlso <{url}> .")
        out.extend(lines)
        w("")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(out) + "\n", encoding="utf-8")

    print("OK — wrote " + str(args.out) + f" (source read as {enc})")
    print(f"  duties:                  {len(duties)}")
    print(f"  owned links:             {emitted_links} distinct ({refs_checked} refs checked, all resolve)")
    print("  dutyRequiresSkill and practices: DERIVED via property chains (not stored)")
    print(f"  derived skills/duty:     min {min(derived_sizes)} / max {max(derived_sizes)} "
          f"(all >= 1, over the schema's chains: {', '.join(skill_chain_cols)})")
    print(f"  deliverable cross-check:  agree {agree}, only-duty-side {only_duty}, "
          f"only-deliverable-side {only_deliv} (soft, reported not gated)")
    print(f"  learn-more sources:      {len(url_label)}")
    print(f"  prose fields:            {len(duties) * len(PROSE)} non-empty")


if __name__ == "__main__":
    main()
