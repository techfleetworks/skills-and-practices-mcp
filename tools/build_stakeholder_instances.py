#!/usr/bin/env python3
"""
Build the Stakeholder A-Box (data/stakeholders.ttl) from the framework source CSV
(upstream: techfleetworks/skills-and-practices-framework):
  stakeholders.csv -> the stakeholders, each with its own name.

This pass models each stakeholder's OWN written facts only. In the built graph
each stakeholder carries:
  - rdfs:label   <- "Name"           (every row)
  - rdfs:comment <- "Stakeholder Description"
                                      (OPTIONAL: blank for all 5 rows today, so no
                                       comment is written; the column exists, so a
                                       later rebuild captures it with no code change)

DEFERRED, by decision (see the schema's STAKEHOLDER ATTRIBUTES note): every
cross-class link — the relevant company types, the deliverables handed to the
stakeholder, and the workshops the stakeholder takes part in. The CompanyType
link in particular has TWO disagreeing source copies (stakeholders."Relevant
Company Types" vs company_type."Stakeholders"); that pass picks one owner and
drift-gates the other, exactly as activity<->milestone was settled. Those links
stay unpopulated until a later, deliberate pass.

Single source: nothing here is derived or mirrored; every triple is the
stakeholder's own fact, written once. The class-level definition already lives in
the schema.

File identity: this source has NO "Data Type" column (unlike the company-type and
job-specialization sources), so there is no Data Type discriminator to gate on.
File identity is guarded instead by requiring the stakeholder-specific
"Stakeholder Description" column, whose presence no other source CSV shares.

Fail-closed: a missing input, an unparsable schema or one missing the class, a
header-only file, a missing consumed column, a row with data but a blank name, a
name that gives an empty slug, or two names that collide to one slug is an ERROR
(exit 1) before anything is written. The one write happens only after every check
passes. (A blank description is LEGITIMATE — every row carries one today — so it
is not gated.)

Run:  python tools/build_stakeholder_instances.py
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
DEFAULT_OUT = REPO_ROOT / "data" / "stakeholders.ttl"

SRC_CSV = "stakeholders.csv"

NAMECOL = "Name"
DESC_COL = "Stakeholder Description"      # -> rdfs:comment (optional); also file-identity guard

CLS = "Stakeholder"
IRI_PREFIX = "stakeholder"

CONSUMED = [NAMECOL, DESC_COL]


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
                    help="folder holding stakeholders.csv")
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
            die(f"stakeholder name '{name}' produces an empty slug")
        if sl in seen_slug:
            die(f"two stakeholders collide to one slug '{IRI_PREFIX}-{sl}': "
                f"'{seen_slug[sl]}' and '{name}'")
        seen_slug[sl] = name

    # --- emit Turtle -----------------------------------------------------------
    out = []
    w = out.append
    w("# Skills and Practices Framework — Stakeholder-class instance data (A-Box)")
    w("#")
    w("# GENERATED FILE. Do not edit by hand. Rebuild with:")
    w("#   python tools/build_stakeholder_instances.py")
    w("# Source: stakeholders.csv (framework data). References the schema by namespace.")
    w("#")
    w("# This pass stores each stakeholder's OWN written facts only: its name")
    w("# (rdfs:label) and, when present, its description (rdfs:comment; blank for all")
    w("# 5 rows today, so none is written yet). Every CROSS-CLASS link (relevant")
    w("# company types, deliverables, workshops) is DEFERRED; the company-type link")
    w("# has two disagreeing source copies to reconcile. See the schema's STAKEHOLDER")
    w("# ATTRIBUTES note.")
    w("")
    w(f"@prefix spf:  <{ns}> .")
    w("@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .")
    w("@prefix owl:  <http://www.w3.org/2002/07/owl#> .")
    w("")
    w("#################################################################")
    w(f"#  Stakeholders ({len(rows)})")
    w("#################################################################")
    n_desc = 0
    for r in rows:
        name = ws(r[NAMECOL])
        parts = ["a spf:Stakeholder", f'rdfs:label "{ttl_str(name)}"@en']
        desc = ws(r.get(DESC_COL))
        if desc:
            parts.append(f'rdfs:comment "{ttl_str(desc)}"@en')
            n_desc += 1
        w(f"spf:{IRI_PREFIX}-{slug(name)} " + " ;\n    ".join(parts) + " .")
        w("")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(out) + "\n", encoding="utf-8")

    print("OK — wrote " + str(args.out) + f" (source read as {enc})")
    print(f"  stakeholders:  {len(rows)}")
    print(f"  descriptions:  {n_desc} (of {len(rows)}; blank is legitimate)")


if __name__ == "__main__":
    main()
