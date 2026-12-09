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

DEFERRED, by decision (see the schema's JOB SPECIALIZATION ATTRIBUTES note): every
cross-class link. The source carries roles/positions in THREE disagreeing columns
("Roles", "Roles 2", "Related Tech Fleet Positions"), the specialization tasks
(Activity individuals), and the project types (ProjectType individuals). The schema
already declares the specialization cross-class properties; they stay unpopulated
until a later pass settles the role modeling.

Single source: nothing here is derived or mirrored; every triple is the
specialization's own fact, written once. The class-level definition already lives
in the schema.

Fail-closed: a missing input, an unparsable schema or one missing the class or the
written property with the shape this generator depends on, a header-only file, a
missing column, a row whose "Data Type" is not "Job Specialization", a row with
data but a blank name, a name that gives an empty slug, or two names that collide
to one slug is an ERROR (exit 1) before anything is written. The one write happens
only after every check passes. (A blank unique-description and a blank category are
LEGITIMATE — some rows carry neither — so they are not gated.)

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

SRC_CSV = "job_specializations.csv"

NAMECOL = "Specialization Name"
DTYPE_COL = "Data Type"
DTYPE_EXPECTED = "Job Specialization"
DESC_COL = "What Makes This Specialization Unique?"      # -> rdfs:comment (optional)
CAT_COL = "Tech Job Category"                            # -> category (optional, multi)

CLS = "JobSpecialization"
IRI_PREFIX = "job-specialization"

CAT_PROP = "specializationTechJobCategory"
# The schema datatype properties this generator writes (checked for shape).
PROSE_PROPS = [CAT_PROP]

CONSUMED = [NAMECOL, DTYPE_COL, DESC_COL, CAT_COL]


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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src-dir", type=Path, default=SRC_DIR,
                    help="folder holding job_specializations.csv")
    ap.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()

    src = args.src_dir / SRC_CSV
    for p in (src, args.schema):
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

    # --- gates: run every check before writing anything ------------------------
    seen_slug = {}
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

    # --- emit Turtle -----------------------------------------------------------
    out = []
    w = out.append
    w("# Skills and Practices Framework — Job Specialization-class instance data (A-Box)")
    w("#")
    w("# GENERATED FILE. Do not edit by hand. Rebuild with:")
    w("#   python tools/build_jobspecialization_instances.py")
    w("# Source: job_specializations.csv (framework data). References the schema by namespace.")
    w("#")
    w("# This pass stores each specialization's OWN written facts only: its name")
    w("# (rdfs:label), what makes it unique (rdfs:comment, present for 20 of 23), and")
    w("# its broad tech job category (spf:specializationTechJobCategory, a short tag,")
    w("# multi-valued where a specialization spans two; 3 rows carry none). Every")
    w("# CROSS-CLASS link (roles/positions in three disagreeing source columns,")
    w("# specialization tasks, project types) is DEFERRED. See the schema's JOB")
    w("# SPECIALIZATION ATTRIBUTES note.")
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
        w(f"spf:{IRI_PREFIX}-{slug(name)} " + " ;\n    ".join(parts) + " .")
        w("")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(out) + "\n", encoding="utf-8")

    print("OK — wrote " + str(args.out) + f" (source read as {enc})")
    print(f"  job specializations: {len(rows)}")
    print(f"  descriptions:        {n_desc} (of {len(rows)}; blank is legitimate)")
    print(f"  tech job categories: {n_cat} value(s) across the specializations")


if __name__ == "__main__":
    main()
