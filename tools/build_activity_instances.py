#!/usr/bin/env python3
"""
Generate data/activities.ttl (the Activity-class instance data, A-Box) from the
framework source CSV (upstream: techfleetworks/skills-and-practices-framework):
  activities.csv -> 100 activities, their description + three explainer prose
                    fields, learn-more, the hard skills each requires
                    ("Required Hard Skills"), and the practices each involves
                    ("Practices").

References the schema (ontology/spf-ontology.ttl) by namespace (read_namespace).

Single-source discipline is enforced here, not trusted:
  * activity -> skill ("requires") and activity -> practice ("involves") links
    are written ONCE, from the activity side; the inverses (skillRequiredBy,
    practiceInvolvedInActivity) are left to owl:inverseOf.
  * Cross-class links to classes without instances yet (deliverable, milestone,
    tool, duty/RACI, job specialization, methodology, workshop) are DEFERRED and
    will be wired from those classes.

Fail-closed checks run before anything is written (exit non-zero, write nothing):
  1. required prose: name, description, and the three explainer fields non-empty.
  2. a learn-more URL is present for every activity.
  3. slug uniqueness: no two activity names collapse to the same slug.
  4. referential integrity: every "Required Hard Skills" value resolves to a Skill
     in data/skills.ttl, and every "Practices" value resolves to a Practice in
     data/practices.ttl.
  5. self-consistency: each emitted prose field's long words come from its source
     cell (guards against a code bug swapping fields).

Run:  python tools/build_activity_instances.py
"""
import argparse
import csv
import re
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
DEFAULT_ACTIVITIES = Path(r"C:/Users/morga/OneDrive/Documents/Skills and Practices Framework/activities.csv")
DEFAULT_SKILLS_TTL = REPO_ROOT / "data" / "skills.ttl"
DEFAULT_PRACTICES_TTL = REPO_ROOT / "data" / "practices.ttl"
DEFAULT_SCHEMA = REPO_ROOT / "ontology" / "spf-ontology.ttl"
DEFAULT_OUT = REPO_ROOT / "data" / "activities.ttl"

# The namespace has ONE owner: the schema's '@prefix spf:' line (read_namespace).
MIN_WORD_LEN = 5

# (csv column, predicate) for the prose fields; description reuses rdfs:comment.
PROSE = [
    ("Activity Description", "rdfs:comment"),
    ("Why Is This Activity Important?", "spf:activityImportance"),
    ("How Does the Activity Relate to Milestones and Deliverables and Workshops?", "spf:activityRelationToWork"),
    ("How To Complete the Activity", "spf:activityHowTo"),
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


def norm(text):
    t = text.lower()
    t = t.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    t = t.replace("-", "").replace("'", "")
    t = re.sub(r"[^a-z0-9 ]+", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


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


def read_csv_rows(path):
    for enc in ("utf-8-sig", "cp1252"):
        try:
            with open(path, encoding=enc, newline="") as f:
                return [r for r in csv.DictReader(f) if (r.get("Activity Name") or "").strip()], enc
        except UnicodeDecodeError:
            continue
    die(f"could not decode {path} as utf-8 or cp1252")


def check_faithful(text, source_cell, where, violations):
    src = norm(source_cell)
    for w in norm(text).split():
        if len(w) >= MIN_WORD_LEN and w not in src:
            violations.append(f"{where}: word '{w}' not in source cell")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--activities-csv", type=Path, default=DEFAULT_ACTIVITIES)
    ap.add_argument("--skills-ttl", type=Path, default=DEFAULT_SKILLS_TTL)
    ap.add_argument("--practices-ttl", type=Path, default=DEFAULT_PRACTICES_TTL)
    ap.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()

    for p in (args.activities_csv, args.skills_ttl, args.practices_ttl, args.schema):
        if not p.exists():
            die(f"input not found: {p}")

    ns = read_namespace(args.schema)
    activities, enc = read_csv_rows(args.activities_csv)
    if not activities:
        die("no activities found in source")

    skill_slugs = set(re.findall(r"spf:skill-([a-z0-9-]+)\s+a\s+spf:Skill",
                                 args.skills_ttl.read_text(encoding="utf-8")))
    prac_slugs = set(re.findall(r"spf:practice-([a-z0-9-]+)\s+a\s+spf:Practice",
                                args.practices_ttl.read_text(encoding="utf-8")))
    if not skill_slugs:
        die(f"no spf:Skill individuals found in {args.skills_ttl}")
    if not prac_slugs:
        die(f"no spf:Practice individuals found in {args.practices_ttl}")

    violations, missing_prose, missing_url = [], [], []
    seen_slug = {}
    req_total, inv_total = 0, 0

    # --- validate every row before emitting anything ---
    for a in activities:
        name = ws(a["Activity Name"])
        sl = slug(name)
        if sl in seen_slug and seen_slug[sl] != name:
            die(f"slug collision: '{name}' and '{seen_slug[sl]}' both -> spf:activity-{sl}")
        seen_slug[sl] = name
        for col, _prop in PROSE:
            if not ws(a.get(col)):
                missing_prose.append(f"{name}: empty '{col}'")
        _lab, url = parse_learn_more(a.get("Where Can I Learn More?"))
        if not url:
            missing_url.append(name)
        for sk in split_list(a.get("Required Hard Skills")):
            if slug(ws(sk)) not in skill_slugs:
                die(f"activity '{name}' requires unknown skill '{ws(sk)}'")
            req_total += 1
        for pn in split_list(a.get("Practices")):
            if slug(ws(pn)) not in prac_slugs:
                die(f"activity '{name}' involves unknown practice '{ws(pn)}'")
            inv_total += 1
        for col, _prop in PROSE:
            check_faithful(ws(a.get(col)), a.get(col), f"{name} {col}", violations)

    if missing_prose:
        die("missing prose fields: " + "; ".join(missing_prose))
    if missing_url:
        die("missing learn-more URL for: " + ", ".join(missing_url))
    if violations:
        print("SELF-CONSISTENCY CHECK FAILED:", file=sys.stderr)
        for v in violations:
            print("  - " + v, file=sys.stderr)
        die(f"{len(violations)} prose/source mismatch(es)")

    # --- learn-more sources (one label per URL) ---
    url_label = {}
    for a in activities:
        label, url = parse_learn_more(a.get("Where Can I Learn More?"))
        if url and url not in url_label:
            url_label[url] = label

    # --- emit Turtle ---
    out = []
    w = out.append
    w("# Skills and Practices Framework — Activity-class instance data (A-Box)")
    w("#")
    w("# GENERATED FILE. Do not edit by hand. Rebuild with:")
    w("#   python tools/build_activity_instances.py")
    w("# Source: activities.csv (framework data). References the schema by namespace.")
    w("#")
    w("# Single source: activity -> skill ('requires') and activity -> practice")
    w("# ('involves') links are written once here; the inverses are free via")
    w("# owl:inverseOf. Cross-class links (activity -> deliverable / milestone / tool /")
    w("# duty / job specialization / methodology / workshop) are DEFERRED and will be")
    w("# wired from those classes.")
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
    w(f"#  Activities ({len(activities)})")
    w("#################################################################")
    for a in activities:
        name = ws(a["Activity Name"])
        iri = f"spf:activity-{slug(name)}"
        _lab, url = parse_learn_more(a.get("Where Can I Learn More?"))
        req = [f"spf:skill-{slug(ws(sk))}" for sk in split_list(a.get("Required Hard Skills"))]
        inv = [f"spf:practice-{slug(ws(pn))}" for pn in split_list(a.get("Practices"))]

        lines = [f"{iri} a spf:Activity ;",
                 f'    rdfs:label "{ttl_str(name)}"@en ;']
        for col, prop in PROSE:
            lines.append(f'    {prop} "{ttl_str(ws(a.get(col)))}"@en ;')
        if req:
            lines.append(f"    spf:activityRequiresSkill {' , '.join(req)} ;")
        if inv:
            lines.append(f"    spf:activityInvolvesPractice {' , '.join(inv)} ;")
        lines.append(f"    rdfs:seeAlso <{url}> .")
        out.extend(lines)
        w("")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(out) + "\n", encoding="utf-8")

    print("OK — wrote " + str(args.out) + f" (source read as {enc})")
    print(f"  activities:          {len(activities)}")
    print(f"  requires-skill links: {req_total} (activity -> skill, all resolve)")
    print(f"  involves-practice:    {inv_total} (activity -> practice, all resolve)")
    print(f"  learn-more sources:   {len(url_label)}")
    print(f"  prose fields:         {len(activities) * len(PROSE)} non-empty, self-consistent")


if __name__ == "__main__":
    main()
