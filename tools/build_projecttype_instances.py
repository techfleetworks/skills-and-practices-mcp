#!/usr/bin/env python3
"""
Build the Project Type A-Box (data/project-types.ttl) from the framework source CSV
(upstream: techfleetworks/skills-and-practices-framework):
  "export - Project Types.csv" -> the project types, each with its own name and
  description.

This pass models each project type's OWN written facts only. In the built graph
each project type carries:
  - rdfs:label   <- "Project Type"
  - rdfs:comment <- "Project Type Description"
Both are always present in the source, so each fails closed on a blank.

The source's "Data Types" column labels only the FIRST row "Project Type" and is
blank on the rest (an export grouping artifact). This generator therefore accepts
a blank "Data Types" and requires only that (a) no row carries a DIFFERENT type
(which would mean a wrong file or a mis-typed row) and (b) at least one row
carries "Project Type" (so a wrong file does not pass silently).

DEFERRED, by decision (see the schema's PROJECT TYPE ATTRIBUTES note): the
class-level definition of spf:ProjectType is blank upstream (the data-types matrix
leaves it empty), so it is left PENDING, not invented. Every cross-class link is
also deferred: the key specializations and functions involved, the per-discipline
deliverables produced, and the product milestones a project type comprises.
Several of those target classes are not built yet.

Single source: nothing here is derived or mirrored; every triple is the project
type's own fact, written once.

Fail-closed: a missing input, an unparsable schema or one missing the class, a
header-only file, a missing column, a row whose "Data Types" is a type other than
"Project Type", no row carrying "Project Type" at all, a row with data but a blank
name, a name that gives an empty slug, two names that collide to one slug, or a
blank description is an ERROR (exit 1) before anything is written. The one write
happens only after every check passes.

Run:  python tools/build_projecttype_instances.py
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
DEFAULT_OUT = REPO_ROOT / "data" / "project-types.ttl"

SRC_CSV = "export - Project Types.csv"

NAMECOL = "Project Type"
DTYPE_COL = "Data Types"
DTYPE_EXPECTED = "Project Type"
DESC_COL = "Project Type Description"

CLS = "ProjectType"
IRI_PREFIX = "project-type"

CONSUMED = [NAMECOL, DTYPE_COL, DESC_COL]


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


def prose(text):
    """Keep the source's line breaks; normalise line endings and trailing spaces."""
    lines = (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return "\n".join(line.rstrip() for line in lines).strip()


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
                    help="folder holding the Project Types CSV")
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
    dtype_seen = False
    for r in rows:
        name = ws(r[NAMECOL])
        sl = slug(name)
        if not sl:
            die(f"project type name '{name}' produces an empty slug")
        if sl in seen_slug:
            die(f"two project types collide to one slug '{IRI_PREFIX}-{sl}': "
                f"'{seen_slug[sl]}' and '{name}'")
        seen_slug[sl] = name
        # "Data Types" only labels the first row in the export; blank is allowed,
        # but a non-blank value other than the expected type is a wrong/mis-typed file.
        dtype = ws(r.get(DTYPE_COL))
        if dtype and dtype != DTYPE_EXPECTED:
            die(f"project type '{name}': '{DTYPE_COL}' is '{dtype}', expected "
                f"'{DTYPE_EXPECTED}' or blank (wrong source file, or a mis-typed row)")
        if dtype == DTYPE_EXPECTED:
            dtype_seen = True
        if not prose(r.get(DESC_COL)):
            die(f"project type '{name}': blank '{DESC_COL}' (a required written field)")
    if not dtype_seen:
        die(f"no row carries '{DTYPE_COL}' = '{DTYPE_EXPECTED}'; wrong source file?")

    # --- emit Turtle -----------------------------------------------------------
    out = []
    w = out.append
    w("# Skills and Practices Framework — Project Type-class instance data (A-Box)")
    w("#")
    w("# GENERATED FILE. Do not edit by hand. Rebuild with:")
    w("#   python tools/build_projecttype_instances.py")
    w("# Source: \"export - Project Types.csv\" (framework data). References the")
    w("# schema by namespace.")
    w("#")
    w("# This pass stores each project type's OWN written facts only: its name")
    w("# (rdfs:label) and description (rdfs:comment). The class-level definition of")
    w("# spf:ProjectType is blank upstream and left PENDING. Every CROSS-CLASS link")
    w("# (key specializations, functions, per-discipline deliverables, product")
    w("# milestones) is DEFERRED; see the schema's PROJECT TYPE ATTRIBUTES note.")
    w("")
    w(f"@prefix spf:  <{ns}> .")
    w("@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .")
    w("@prefix owl:  <http://www.w3.org/2002/07/owl#> .")
    w("")
    w("#################################################################")
    w(f"#  Project types ({len(rows)})")
    w("#################################################################")
    for r in rows:
        name = ws(r[NAMECOL])
        parts = ["a spf:ProjectType", f'rdfs:label "{ttl_str(name)}"@en',
                 f'rdfs:comment "{ttl_str(prose(r.get(DESC_COL)))}"@en']
        w(f"spf:{IRI_PREFIX}-{slug(name)} " + " ;\n    ".join(parts) + " .")
        w("")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(out) + "\n", encoding="utf-8")

    print("OK — wrote " + str(args.out) + f" (source read as {enc})")
    print(f"  project types:     {len(rows)}")


if __name__ == "__main__":
    main()
