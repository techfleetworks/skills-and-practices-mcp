#!/usr/bin/env python3
"""
Build the Methodology A-Box (data/methodologies.ttl) from the framework source
CSV (upstream: techfleetworks/skills-and-practices-framework):
  agile_methodologies.csv -> the agile methodologies, each with its own written
  facts and a learn-more link.

This pass models each methodology's OWN facts only. In the built graph each
methodology carries:
  - rdfs:label                      <- "Agile Method Name"
  - spf:methodologyWhenUsed         <- "When Is This Method Used?"
  - spf:methodologyCreatedBy        <- "Who Created This Method?"
  - spf:methodologyComparison       <- "How Does This Method Compare to to Other Agile Methods?"
  - spf:methodologyWorkEnvironments <- "During While Kinds of Work Environments Is It Best to Use This Method?"
  - spf:methodologySteps            <- "Steps to Perform the Method" (a prose summary)
  - rdfs:seeAlso                    <- "Resource to Learn More" (a learn-more URL)
All five written fields are always present in the source, so each fails closed on
a blank.

DEFERRED, by decision (see the schema's METHODOLOGY ATTRIBUTES note): the tasks a
methodology involves (they resolve to existing spf:Activity individuals) and the
job roles that use it (they resolve to existing spf:JobFunction individuals) are
cross-class links other classes own, and the source carries them per role plus an
"all tasks" roll-up that is NOT the union of the per-role lists, so the intended
shape is a modeling decision left for the maintainer. "Other agile methods" is a
complete graph in the source (every method lists every other), so it carries no
signal to store. The splash image is presentation metadata, not stored.

Single source: nothing here is derived or mirrored; every triple is the
methodology's own fact, written once.

Fail-closed: a missing input, an unparsable schema, a schema that does not declare
the class or a written property with the shape this generator depends on, a
header-only file, a missing column, a row whose "Data Type" is not "Methodology",
a row with data but a blank name, a name that gives an empty slug, two rows that
collide to one slug, a blank written field, or a learn-more link that is not a
well-formed http(s) URL is an ERROR (exit 1) before anything is written. The one
write happens only after every check passes.

Run:  python tools/build_methodology_instances.py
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
DEFAULT_OUT = REPO_ROOT / "data" / "methodologies.ttl"

SRC_CSV = "agile_methodologies.csv"

NAMECOL = "Agile Method Name"
DTYPE_COL = "Data Type"
DTYPE_EXPECTED = "Methodology"
SEEALSO_COL = "Resource to Learn More"

CLS = "Methodology"

# (csv column, schema property local name) for the written fields.
PROSE = {
    "When Is This Method Used?": "methodologyWhenUsed",
    "Who Created This Method?": "methodologyCreatedBy",
    "How Does This Method Compare to to Other Agile Methods?": "methodologyComparison",
    "During While Kinds of Work Environments Is It Best to Use This Method?": "methodologyWorkEnvironments",
    "Steps to Perform the Method": "methodologySteps",
}

CONSUMED = [NAMECOL, DTYPE_COL, SEEALSO_COL] + list(PROSE)

URL_RE = re.compile(r"https?://[^\s<>\"{}|\\^`]+")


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
    for prop in PROSE.values():
        if (NS[prop], RDF.type, OWL.DatatypeProperty) not in g:
            die(f"schema does not declare spf:{prop} as an owl:DatatypeProperty")
        if (NS[prop], RDFS.domain, NS[CLS]) not in g:
            die(f"spf:{prop} must have rdfs:domain spf:{CLS}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src-dir", type=Path, default=SRC_DIR,
                    help="folder holding agile_methodologies.csv")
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
            die(f"methodology name '{name}' produces an empty slug")
        if sl in seen_slug:
            die(f"two methodologies collide to one slug 'methodology-{sl}': "
                f"'{seen_slug[sl]}' and '{name}'")
        seen_slug[sl] = name
        dtype = ws(r.get(DTYPE_COL))
        if dtype != DTYPE_EXPECTED:
            die(f"methodology '{name}': '{DTYPE_COL}' is '{dtype}', expected '{DTYPE_EXPECTED}' "
                f"(wrong source file, or a mis-typed row)")
        for col in PROSE:
            if not prose(r.get(col)):
                die(f"methodology '{name}': blank '{col}' (a required written field)")
        url = (r.get(SEEALSO_COL) or "").strip()
        if not url:
            die(f"methodology '{name}': blank '{SEEALSO_COL}' (the learn-more link)")
        if not URL_RE.fullmatch(url):
            die(f"methodology '{name}': '{SEEALSO_COL}' is not a well-formed http(s) URL: '{url[:80]}'")

    # --- emit Turtle -----------------------------------------------------------
    out = []
    w = out.append
    w("# Skills and Practices Framework — Methodology-class instance data (A-Box)")
    w("#")
    w("# GENERATED FILE. Do not edit by hand. Rebuild with:")
    w("#   python tools/build_methodology_instances.py")
    w("# Source: agile_methodologies.csv (framework data). References the schema by namespace.")
    w("#")
    w("# This pass stores each methodology's OWN written facts only. The tasks it")
    w("# involves (spf:Activity) and the job roles that use it (spf:JobFunction) are")
    w("# cross-class links DEFERRED to a later pass, with 'other agile methods' and the")
    w("# splash image; see the schema's METHODOLOGY ATTRIBUTES note.")
    w("")
    w(f"@prefix spf:  <{ns}> .")
    w("@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .")
    w("@prefix owl:  <http://www.w3.org/2002/07/owl#> .")
    w("")
    w("#################################################################")
    w(f"#  Methodologies ({len(rows)})")
    w("#################################################################")
    n_prose = 0
    for r in rows:
        name = ws(r[NAMECOL])
        parts = ["a spf:Methodology", f'rdfs:label "{ttl_str(name)}"@en']
        for col, prop in PROSE.items():
            text = prose(r.get(col))
            parts.append(f'spf:{prop} "{ttl_str(text)}"@en')
            n_prose += 1
        url = (r.get(SEEALSO_COL) or "").strip()
        parts.append(f"rdfs:seeAlso <{url}>")
        w(f"spf:methodology-{slug(name)} " + " ;\n    ".join(parts) + " .")
        w("")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(out) + "\n", encoding="utf-8")

    print("OK — wrote " + str(args.out) + f" (source read as {enc})")
    print(f"  methodologies:     {len(rows)}")
    print(f"  written fields:    {n_prose}")
    print(f"  learn-more links:  {len(rows)}")


if __name__ == "__main__":
    main()
