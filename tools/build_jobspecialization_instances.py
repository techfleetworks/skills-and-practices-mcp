#!/usr/bin/env python3
"""
Build the Job Specialization A-Box (data/job-specializations.ttl) from the framework
source CSV (upstream: techfleetworks/skills-and-practices-framework):
  job_specializations.csv -> the job specializations, each with its own name, what
  makes it unique, and its broad tech job category.

This pass models each specialization's OWN written facts only. In the built graph
each specialization carries:
  - rdfs:label                        <- "Specialization Name"  (every row)
  - rdfs:comment                      <- "What Makes This Specialization Unique?"
                                         (OPTIONAL: present for 20 of the 23 rows)
  - spf:specializationTechJobCategory <- "Tech Job Category"
                                         (OPTIONAL, multi-valued: a cell naming two
                                          categories is split on the comma; 3 blank)

One cross-class CONTEXT link is added as of 0.32.0, OWNED on the specialization side
(the source lists it on the specialization row):

  - ACTIVITIES ("Specialization Tasks", 146 edges). NEW
    spf:specializationFocusesOnActivity (JobSpecialization -> Activity); the reverse
    spf:activityCallsForSpecialization is free via owl:inverseOf and is NOT stored.
    This connects the previously isolated specialization class into the activity
    spine. A second source copy, activities."Associated Job Specializations", AGREES
    exactly today (146=146) and is used only to MIRROR-check the owned link, never
    written. A disagreement means the owned fact has two stories, so the build stops.

STILL DEFERRED, by decision (see the schema's JOB SPECIALIZATION ATTRIBUTES note):
the remaining cross-class links. The source carries roles/positions in THREE
disagreeing columns ("Roles", "Roles 2", "Related Tech Fleet Positions") and the
project types (ProjectType individuals). The schema already declares the other
specialization cross-class properties; they stay unpopulated until a later pass
settles the role modeling.

Single source: the own facts and the activity link are each written once from the
specialization-owned source; the activity link's reverse is free via owl:inverseOf,
and its second source copy is only mirror-checked, never written.

Fail-closed: a missing input, an unparsable schema or one missing the class or a
written property with the shape this generator depends on, a header-only file, a
missing column, a row whose "Data Type" is not "Job Specialization", a row with
data but a blank name, a name that gives an empty slug, two names that collide to
one slug, an activity value that does not resolve to a built individual, an
"Associated Job Specializations" value that is not a known specialization, or an
ACTIVITY MIRROR mismatch is an ERROR (exit 1) before anything is written. The one
write happens only after every check passes. (A blank unique-description and a blank
category are LEGITIMATE — some rows carry neither — so they are not gated.)

Run:  python tools/build_jobspecialization_instances.py
"""
import argparse
import csv
import re
import sys
from pathlib import Path

from rdflib import Graph, Namespace, OWL, RDF, RDFS

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
SRC_DIR = Path(r"C:/Users/morga/OneDrive/Documents/Skills and Practices Framework")
DEFAULT_SCHEMA = REPO_ROOT / "ontology" / "spf-ontology.ttl"
DEFAULT_OUT = REPO_ROOT / "data" / "job-specializations.ttl"
DEFAULT_ACTIVITIES_TTL = REPO_ROOT / "data" / "activities.ttl"

SRC_CSV = "job_specializations.csv"

NAMECOL = "Specialization Name"
DTYPE_COL = "Data Type"
DTYPE_EXPECTED = "Job Specialization"
DESC_COL = "What Makes This Specialization Unique?"      # -> rdfs:comment (optional)
CAT_COL = "Tech Job Category"                            # -> category (optional, multi)
TASKS_COL = "Specialization Tasks"                       # -> activity link (owned)

CLS = "JobSpecialization"
IRI_PREFIX = "job-specialization"

CAT_PROP = "specializationTechJobCategory"
# The schema datatype properties this generator writes (checked for shape).
PROSE_PROPS = [CAT_PROP]

# Cross-class link (owned on the specialization side): specialization -> activity.
ACT_PROP = "specializationFocusesOnActivity"            # JobSpecialization -> Activity (new)
# Mirror source for the activity link (the second copy; read only, never written).
ACT_SRC_CSV = "activities.csv"
ACT_NAMECOL = "Activity Name"
ACT_REV_COL = "Associated Job Specializations"         # activities.csv: which specializations

CONSUMED = [NAMECOL, DTYPE_COL, DESC_COL, CAT_COL, TASKS_COL]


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


def split_cell(cell):
    """Split a list cell as one CSV record, so an item that itself contains a comma
    and is double-quoted by the source (e.g. an activity name with a comma) is kept
    whole instead of shattered on the inner comma."""
    cell = (cell or "").strip()
    if not cell:
        return []
    return [p.strip() for p in next(csv.reader([cell])) if p.strip()]


def local(iri):
    return str(iri).rsplit("#", 1)[-1]


def load_individuals(ttl_path, cls, ns):
    """Valid link targets: the individuals of `cls` in a BUILT sibling A-Box file,
    read by rdflib parse (not line-regex) so a reformat cannot silently shrink the
    set. Returns their local names (e.g. 'activity-market-research')."""
    g = Graph()
    try:
        g.parse(str(ttl_path), format="turtle")
    except Exception as e:
        die(f"could not parse {ttl_path}: {e}")
    NS = Namespace(ns)
    locals_ = {local(s) for s in g.subjects(RDF.type, NS[cls])}
    if not locals_:
        die(f"no spf:{cls} individuals found in {ttl_path}")
    return locals_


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


def bind_schema(schema_path, ns):
    """Confirm the class and the written datatype property exist with the SHAPE this
    generator depends on, read from the schema. Dies on drift."""
    NS = Namespace(ns)
    g = Graph()
    try:
        g.parse(data=schema_path.read_text(encoding="utf-8"), format="turtle")
    except Exception as e:
        die(f"could not parse schema {schema_path}: {e}")
    if (NS[CLS], RDF.type, OWL.Class) not in g:
        die(f"schema does not declare spf:{CLS} as an owl:Class")
    for prop in PROSE_PROPS:
        if (NS[prop], RDF.type, OWL.DatatypeProperty) not in g:
            die(f"schema does not declare spf:{prop} as an owl:DatatypeProperty")
        if (NS[prop], RDFS.domain, NS[CLS]) not in g:
            die(f"spf:{prop} must have rdfs:domain spf:{CLS}")
    # the cross-class activity link (new object property, specialization -> activity)
    if (NS[ACT_PROP], RDF.type, OWL.ObjectProperty) not in g:
        die(f"schema does not declare spf:{ACT_PROP} as an owl:ObjectProperty")
    if (NS[ACT_PROP], RDFS.domain, NS[CLS]) not in g:
        die(f"spf:{ACT_PROP} must have rdfs:domain spf:{CLS}")
    if (NS[ACT_PROP], RDFS.range, NS["Activity"]) not in g:
        die(f"spf:{ACT_PROP} must have rdfs:range spf:Activity")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src-dir", type=Path, default=SRC_DIR,
                    help="folder holding job_specializations.csv and activities.csv")
    ap.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--activities-ttl", type=Path, default=DEFAULT_ACTIVITIES_TTL)
    args = ap.parse_args()

    src = args.src_dir / SRC_CSV
    activities_csv = args.src_dir / ACT_SRC_CSV
    for p in (src, activities_csv, args.schema, args.activities_ttl):
        if not p.exists():
            die(f"input not found: {p}")

    ns = read_namespace(args.schema)
    bind_schema(args.schema, ns)

    rows, enc = read_csv_rows(src, NAMECOL)
    if not rows:
        die(f"{SRC_CSV} has no rows")
    absent = [c for c in CONSUMED if c not in rows[0]]
    if absent:
        die(f"{SRC_CSV} is missing consumed column(s): " + ", ".join(absent))

    # Valid link targets (the owned truth in the built sibling activities A-Box).
    activity_locals = load_individuals(args.activities_ttl, "Activity", ns)

    # --- gates: run every check before writing anything ------------------------
    seen_slug = {}
    act_edges = set()   # (specialization slug, activity slug)
    for r in rows:
        name = ws(r[NAMECOL])
        sl = slug(name)
        if not sl:
            die(f"job specialization name '{name}' produces an empty slug")
        if sl in seen_slug:
            die(f"two job specializations collide to one slug '{IRI_PREFIX}-{sl}': "
                f"'{seen_slug[sl]}' and '{name}'")
        seen_slug[sl] = name
        dtype = ws(r.get(DTYPE_COL))
        if dtype != DTYPE_EXPECTED:
            die(f"job specialization '{name}': '{DTYPE_COL}' is '{dtype}', expected "
                f"'{DTYPE_EXPECTED}' (wrong source file, or a mis-typed row)")
        # referential integrity: every named activity must resolve to a built
        # individual (an unresolvable value would be dropped from the mirror compare).
        for an in split_cell(r.get(TASKS_COL)):
            if f"activity-{slug(ws(an))}" not in activity_locals:
                die(f"job specialization '{name}' lists unknown activity '{ws(an)}'")
            act_edges.add((sl, slug(ws(an))))

    js_slugs = set(seen_slug)

    # --- MIRROR gate: activity link. specialization side == activities.csv side. ---
    act_rows, _ = read_csv_rows(activities_csv, ACT_NAMECOL)
    if ACT_REV_COL not in (act_rows[0] if act_rows else {}):
        die(f"{ACT_SRC_CSV} is missing the mirror column '{ACT_REV_COL}'")
    mirror_act = {(slug(ws(s)), slug(ws(a[ACT_NAMECOL])))
                  for a in act_rows for s in split_cell(a.get(ACT_REV_COL))}
    # The activities.csv column names specializations; fail closed if it names one
    # this file does not define (it would be dropped from the compare).
    unknown_js = {s for (s, _a) in mirror_act if s not in js_slugs}
    if unknown_js:
        die(f"{ACT_SRC_CSV} '{ACT_REV_COL}' names unknown specialization(s): "
            f"{sorted(unknown_js)}")
    only_owner = act_edges - mirror_act
    only_mirror = mirror_act - act_edges
    if only_owner or only_mirror:
        die(f"ACTIVITY MIRROR mismatch: {len(only_owner)} pair(s) only on the "
            f"specialization side, {len(only_mirror)} only on the activity side. "
            f"The owned link has two stories. examples owner-only={sorted(only_owner)[:3]} "
            f"mirror-only={sorted(only_mirror)[:3]}")

    # --- emit Turtle -----------------------------------------------------------
    out = []
    w = out.append
    w("# Skills and Practices Framework — Job Specialization-class instance data (A-Box)")
    w("#")
    w("# GENERATED FILE. Do not edit by hand. Rebuild with:")
    w("#   python tools/build_jobspecialization_instances.py")
    w("# Source: job_specializations.csv (framework data). References the schema by namespace.")
    w("#")
    w("# This stores each specialization's OWN written facts: its name (rdfs:label),")
    w("# what makes it unique (rdfs:comment, present for 20 of 23), and its broad tech")
    w("# job category (spf:specializationTechJobCategory, a short tag, multi-valued")
    w("# where a specialization spans two; 3 rows carry none). It also OWNS one")
    w("# cross-class link, spf:specializationFocusesOnActivity (JobSpecialization ->")
    w('# Activity) from "Specialization Tasks" (146 edges); the reverse is free via')
    w('# owl:inverseOf and is NOT stored, and the activity-side copy (activities.csv')
    w('# "Associated Job Specializations") is used only to mirror-check it, never')
    w("# written. The remaining cross-class links (roles/positions in three disagreeing")
    w("# columns, project types) stay DEFERRED. See the schema's JOB SPECIALIZATION note.")
    w("")
    w(f"@prefix spf:  <{ns}> .")
    w("@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .")
    w("@prefix owl:  <http://www.w3.org/2002/07/owl#> .")
    w("")
    w("#################################################################")
    w(f"#  Job specializations ({len(rows)})")
    w("#################################################################")
    n_desc = 0
    n_cat = 0
    for r in rows:
        name = ws(r[NAMECOL])
        parts = ["a spf:JobSpecialization", f'rdfs:label "{ttl_str(name)}"@en']
        desc = ws(r.get(DESC_COL))
        if desc:
            parts.append(f'rdfs:comment "{ttl_str(desc)}"@en')
            n_desc += 1
        # category: split on comma, de-dup preserving order, one value each
        cats = list(dict.fromkeys(ws(c) for c in split_list(r.get(CAT_COL))))
        if cats:
            joined = " , ".join(f'"{ttl_str(c)}"@en' for c in cats)
            parts.append(f"spf:{CAT_PROP} {joined}")
            n_cat += len(cats)
        acts = sorted(dict.fromkeys(
            f"spf:activity-{slug(ws(an))}" for an in split_cell(r.get(TASKS_COL))))
        if acts:
            parts.append(f"spf:{ACT_PROP} {' , '.join(acts)}")
        w(f"spf:{IRI_PREFIX}-{slug(name)} " + " ;\n    ".join(parts) + " .")
        w("")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(out) + "\n", encoding="utf-8")

    print("OK — wrote " + str(args.out) + f" (source read as {enc})")
    print(f"  job specializations: {len(rows)}")
    print(f"  descriptions:        {n_desc} (of {len(rows)}; blank is legitimate)")
    print(f"  tech job categories: {n_cat} value(s) across the specializations")
    print(f"  activity links:      {len(act_edges):>4} (specialization -> activity, all resolve)")
    print(f"  activity mirror:     {len(act_edges)} pairs agree on both sides")


if __name__ == "__main__":
    main()
