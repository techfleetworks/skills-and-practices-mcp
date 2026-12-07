#!/usr/bin/env python3
"""
Build the Company Type A-Box (data/company-types.ttl) from the framework source CSV
(upstream: techfleetworks/skills-and-practices-framework):
  company_type.csv -> the company types, each with its own name.

This pass models each company type's OWN written facts only. In the built graph
each company type carries:
  - rdfs:label   <- "Name"

The source has NO per-row description: its "Work Type Description" column is empty
for every row, so no rdfs:comment is written (the class-level definition already
lives in the schema). The name is therefore the only self-owned fact.

DEFERRED, by decision (see the schema's COMPANY TYPE ATTRIBUTES note): every
cross-class link — the key project deliverables for the environment and the
stakeholders a company type works with. Those target classes (Deliverable is
built; Stakeholder is not) are linked in a later, deliberate pass.

Single source: nothing here is derived or mirrored; every triple is the company
type's own fact, written once.

Fail-closed: a missing input, an unparsable schema or one missing the class, a
header-only file, a missing column, a row whose "Data Type" is not "Company Type",
a row with data but a blank name, a name that gives an empty slug, or two names
that collide to one slug is an ERROR (exit 1) before anything is written. The one
write happens only after every check passes.

Run:  python tools/build_companytype_instances.py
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
DEFAULT_SCHEMA = REPO_ROOT / "ontology" / "spf-ontology.ttl"
DEFAULT_OUT = REPO_ROOT / "data" / "company-types.ttl"

SRC_CSV = "company_type.csv"

NAMECOL = "Name"
DTYPE_COL = "Data Type"
DTYPE_EXPECTED = "Company Type"

CLS = "CompanyType"
IRI_PREFIX = "company-type"

CONSUMED = [NAMECOL, DTYPE_COL]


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
    """Confirm the class exists, read from the schema. Dies on drift."""
    NS = Namespace(ns)
    g = Graph()
    try:
        g.parse(data=schema_path.read_text(encoding="utf-8"), format="turtle")
    except Exception as e:
        die(f"could not parse schema {schema_path}: {e}")
    if (NS[CLS], RDF.type, OWL.Class) not in g:
        die(f"schema does not declare spf:{CLS} as an owl:Class")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src-dir", type=Path, default=SRC_DIR,
                    help="folder holding company_type.csv")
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
            die(f"company type name '{name}' produces an empty slug")
        if sl in seen_slug:
            die(f"two company types collide to one slug '{IRI_PREFIX}-{sl}': "
                f"'{seen_slug[sl]}' and '{name}'")
        seen_slug[sl] = name
        dtype = ws(r.get(DTYPE_COL))
        if dtype != DTYPE_EXPECTED:
            die(f"company type '{name}': '{DTYPE_COL}' is '{dtype}', expected "
                f"'{DTYPE_EXPECTED}' (wrong source file, or a mis-typed row)")

    # --- emit Turtle -----------------------------------------------------------
    out = []
    w = out.append
    w("# Skills and Practices Framework — Company Type-class instance data (A-Box)")
    w("#")
    w("# GENERATED FILE. Do not edit by hand. Rebuild with:")
    w("#   python tools/build_companytype_instances.py")
    w("# Source: company_type.csv (framework data). References the schema by namespace.")
    w("#")
    w("# This pass stores each company type's OWN written facts only: its name")
    w("# (rdfs:label). The source's \"Work Type Description\" column is blank for every")
    w("# row, so no rdfs:comment is written (the class-level definition is in the")
    w("# schema). Every CROSS-CLASS link (key project deliverables, stakeholders) is")
    w("# DEFERRED; see the schema's COMPANY TYPE ATTRIBUTES note.")
    w("")
    w(f"@prefix spf:  <{ns}> .")
    w("@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .")
    w("@prefix owl:  <http://www.w3.org/2002/07/owl#> .")
    w("")
    w("#################################################################")
    w(f"#  Company types ({len(rows)})")
    w("#################################################################")
    for r in rows:
        name = ws(r[NAMECOL])
        w(f'spf:{IRI_PREFIX}-{slug(name)} a spf:CompanyType ;')
        w(f'    rdfs:label "{ttl_str(name)}"@en .')
        w("")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(out) + "\n", encoding="utf-8")

    print("OK — wrote " + str(args.out) + f" (source read as {enc})")
    print(f"  company types:     {len(rows)}")


if __name__ == "__main__":
    main()
