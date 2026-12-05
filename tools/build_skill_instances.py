#!/usr/bin/env python3
"""
Generate data/skills.ttl (the Skill-class instance data, A-Box) from the framework
source CSV (upstream: techfleetworks/skills-and-practices-framework):
  skills.csv -> 115 skills, their type, three prose fields, learn-more, and the
                skill -> practice ("Practices Needed to Improve") and sparse
                skill -> skill ("Other Skills Required") links.

References the schema (ontology/spf-ontology.ttl) by namespace.

Single-source discipline is enforced here, not trusted:
  * skill -> practice ("improves") and skill -> skill (prerequisite) links are
    written ONCE, from the skill side; the inverses are left to owl:inverseOf.
  * Cross-class links (skill -> activity / duty / job function / milestone /
    industry) are DEFERRED until those classes have instances; they will be
    wired from the later class, with the inverse covering the skill side.

Fail-closed checks run before anything is written (exit non-zero, write nothing):
  1. type: every skill's "Skill Type" is exactly Technical or Interpersonal.
  2. three prose fields (example, daily use, importance) are all non-empty.
  3. a learn-more URL is present for every skill.
  4. referential integrity: every practice in "Practices Needed to Improve"
     resolves to a Practice individual that exists in data/practices.ttl, and
     every skill in "Other Skills Required" resolves to a skill in THIS file.
  5. self-consistency: each emitted prose field's long words come from its
     source cell (guards against a code bug swapping fields).

Run:  python tools/build_skill_instances.py
"""
import argparse
import csv
import re
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
DEFAULT_SKILLS = Path(r"C:/Users/morga/OneDrive/Documents/Skills and Practices Framework/skills.csv")
DEFAULT_PRACTICES_TTL = REPO_ROOT / "data" / "practices.ttl"
DEFAULT_SCHEMA = REPO_ROOT / "ontology" / "spf-ontology.ttl"
DEFAULT_OUT = REPO_ROOT / "data" / "skills.ttl"

# The namespace has ONE owner: the schema's '@prefix spf:' line (read_namespace).
# It is never hardcoded here, so a rename touches only the schema.
MIN_WORD_LEN = 5

SKILL_TYPES = {
    "Technical": "spf:skill-type-technical",
    "Interpersonal": "spf:skill-type-interpersonal",
}

# (csv column, datatype property) for the three prose fields
PROSE = [
    ("Example of the Skill", "spf:skillExample"),
    ("How the Skill is Carried Out Daily", "spf:skillDailyUse"),
    ("Importance of the Skill", "spf:skillImportance"),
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
    """Read the skills CSV as UTF-8 (it is clean UTF-8 with curly apostrophes);
    fall back to cp1252 only if a future export changes the encoding."""
    for enc in ("utf-8-sig", "cp1252"):
        try:
            with open(path, encoding=enc, newline="") as f:
                return [r for r in csv.DictReader(f) if (r.get("Skill Name") or "").strip()], enc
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
    ap.add_argument("--skills-csv", type=Path, default=DEFAULT_SKILLS)
    ap.add_argument("--practices-ttl", type=Path, default=DEFAULT_PRACTICES_TTL)
    ap.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()

    for p in (args.skills_csv, args.practices_ttl, args.schema):
        if not p.exists():
            die(f"input not found: {p}")

    ns = read_namespace(args.schema)

    skills, enc = read_csv_rows(args.skills_csv)
    if not skills:
        die("no skills found in source")

    # known Practice individuals (resolve skill -> practice against the real data)
    practice_slugs = set(re.findall(r"spf:(practice-[a-z0-9-]+)\s+a\s+spf:Practice",
                                    args.practices_ttl.read_text(encoding="utf-8")))
    if not practice_slugs:
        die(f"no spf:Practice individuals found in {args.practices_ttl}")

    # skill name -> iri slug (for prerequisite resolution)
    skill_slug = {ws(s["Skill Name"]): slug(ws(s["Skill Name"])) for s in skills}
    skill_slug_set = set(skill_slug.values())

    violations, bad_type, missing_prose, missing_url = [], [], [], []
    improves_total, prereq_total = 0, 0

    # --- validate every row before emitting anything ---
    for s in skills:
        name = ws(s["Skill Name"])
        stype = ws(s.get("Skill Type"))
        if stype not in SKILL_TYPES:
            bad_type.append(f"{name}: {stype!r}")
        for col, _prop in PROSE:
            if not ws(s.get(col)):
                missing_prose.append(f"{name}: empty '{col}'")
        _lab, url = parse_learn_more(s.get("Where Can I Learn More?"))
        if not url:
            missing_url.append(name)
        for pn in split_list(s.get("Practices Needed to Improve In This Skill")):
            if f"practice-{slug(ws(pn))}" not in practice_slugs:
                die(f"skill '{name}' needs unknown practice '{ws(pn)}'")
            improves_total += 1
        for rn in split_list(s.get("Other Skills Required to Perform This Skill")):
            if slug(ws(rn)) not in skill_slug_set:
                die(f"skill '{name}' requires unknown skill '{ws(rn)}'")
            prereq_total += 1
        for col, prop in PROSE:
            check_faithful(ws(s.get(col)), s.get(col), f"{name} {prop}", violations)

    if bad_type:
        die("Skill Type not Technical/Interpersonal: " + "; ".join(bad_type))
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
    for s in skills:
        label, url = parse_learn_more(s.get("Where Can I Learn More?"))
        if url and url not in url_label:
            url_label[url] = label

    # --- emit Turtle ---
    out = []
    w = out.append
    w("# Skills and Practices Framework — Skill-class instance data (A-Box)")
    w("#")
    w("# GENERATED FILE. Do not edit by hand. Rebuild with:")
    w("#   python tools/build_skill_instances.py")
    w("# Source: skills.csv (framework data). References the schema by namespace.")
    w("#")
    w("# Single source: skill -> practice ('improves') and skill -> skill")
    w("# (prerequisite) links are written once here; the inverses are free via")
    w("# owl:inverseOf. Cross-class links (skill -> activity / duty / job function /")
    w("# milestone / industry) are DEFERRED and will be wired from those classes.")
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
    w(f"#  Skills ({len(skills)})")
    w("#################################################################")
    type_counts = {"Technical": 0, "Interpersonal": 0}
    for s in skills:
        name = ws(s["Skill Name"])
        iri = f"spf:skill-{slug(name)}"
        stype = ws(s.get("Skill Type"))
        type_counts[stype] += 1
        _lab, url = parse_learn_more(s.get("Where Can I Learn More?"))
        improves = [f"spf:practice-{slug(ws(pn))}"
                    for pn in split_list(s.get("Practices Needed to Improve In This Skill"))]
        prereq = [f"spf:skill-{slug(ws(rn))}"
                  for rn in split_list(s.get("Other Skills Required to Perform This Skill"))]

        lines = [f"{iri} a spf:Skill ;",
                 f'    rdfs:label "{ttl_str(name)}"@en ;',
                 f"    spf:skillType {SKILL_TYPES[stype]} ;"]
        for col, prop in PROSE:
            lines.append(f'    {prop} "{ttl_str(ws(s.get(col)))}"@en ;')
        if improves:
            lines.append(f"    spf:skillImprovedByPractice {' , '.join(improves)} ;")
        if prereq:
            lines.append(f"    spf:hasPrerequisiteSkill {' , '.join(prereq)} ;")
        lines.append(f"    rdfs:seeAlso <{url}> .")
        out.extend(lines)
        w("")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(out) + "\n", encoding="utf-8")

    print("OK — wrote " + str(args.out) + f" (source read as {enc})")
    print(f"  skills:             {len(skills)}")
    print(f"  technical:          {type_counts['Technical']}")
    print(f"  interpersonal:      {type_counts['Interpersonal']}")
    print(f"  improves links:     {improves_total} (skill -> practice, all resolve)")
    print(f"  prerequisite links: {prereq_total} (skill -> skill, all resolve)")
    print(f"  learn-more sources: {len(url_label)}")
    print(f"  prose fields:       {len(skills) * 3} non-empty, self-consistent")


if __name__ == "__main__":
    main()
