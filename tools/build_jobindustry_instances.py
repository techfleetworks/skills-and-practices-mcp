#!/usr/bin/env python3
"""
Build the Job Industry A-Box (data/job-industries.ttl) from the framework source CSV
(upstream: techfleetworks/skills-and-practices-framework):
  job_industry.csv -> the job industries, each with its own name and common job
  titles.

This pass models each job industry's OWN written facts only. In the built graph
each job industry carries:
  - rdfs:label                 <- "Job Industry Name"
  - spf:industryCommonJobTitles <- "Common Job Titles Within This Industry"
Both are present for every row in the source, so each fails closed on a blank.

DEFERRED, by decision (see the schema's JOB INDUSTRY ATTRIBUTES note): every
cross-class link — the transferable technical and interpersonal skills coming
from the industry (they are Skill individuals), and the weak "industry shapes
which X matters" family. The "Transitioning into ... Roles/Jobs" columns carry
only the industry's own name (a self-reference), so they hold no signal and are
not modeled.

Single source: nothing here is derived or mirrored; every triple is the industry's
own fact, written once. The class-level definition already lives in the schema.

Fail-closed: a missing input, an unparsable schema or one missing the class or the
written property with the shape this generator depends on, a header-only file, a
missing column, a row whose "Data Type" is not "Job Industry", a row with data but
a blank name, a name that gives an empty slug, two names that collide to one slug,
or a blank written field is an ERROR (exit 1) before anything is written. The one
write happens only after every check passes.

Run:  python tools/build_jobindustry_instances.py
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
DEFAULT_OUT = REPO_ROOT / "data" / "job-industries.ttl"

SRC_CSV = "job_industry.csv"

NAMECOL = "Job Industry Name"
DTYPE_COL = "Data Type"
DTYPE_EXPECTED = "Job Industry"

CLS = "JobIndustry"
IRI_PREFIX = "job-industry"

# (csv column, predicate) for the written fields.
PROSE = [
    ("Common Job Titles Within This Industry", "spf:industryCommonJobTitles"),
]
# The schema properties this generator writes (checked for shape in the schema).
PROSE_PROPS = ["industryCommonJobTitles"]

CONSUMED = [NAMECOL, DTYPE_COL] + [c for c, _ in PROSE]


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
    """Confirm the class and the written property exist with the SHAPE this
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
                    help="folder holding job_industry.csv")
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
            die(f"job industry name '{name}' produces an empty slug")
        if sl in seen_slug:
            die(f"two job industries collide to one slug '{IRI_PREFIX}-{sl}': "
                f"'{seen_slug[sl]}' and '{name}'")
        seen_slug[sl] = name
        dtype = ws(r.get(DTYPE_COL))
        if dtype != DTYPE_EXPECTED:
            die(f"job industry '{name}': '{DTYPE_COL}' is '{dtype}', expected "
                f"'{DTYPE_EXPECTED}' (wrong source file, or a mis-typed row)")
        for col, _prop in PROSE:
            if not prose(r.get(col)):
                die(f"job industry '{name}': blank '{col}' (a required written field)")

    # --- emit Turtle -----------------------------------------------------------
    out = []
    w = out.append
    w("# Skills and Practices Framework — Job Industry-class instance data (A-Box)")
    w("#")
    w("# GENERATED FILE. Do not edit by hand. Rebuild with:")
    w("#   python tools/build_jobindustry_instances.py")
    w("# Source: job_industry.csv (framework data). References the schema by namespace.")
    w("#")
    w("# This pass stores each job industry's OWN written facts only: its name")
    w("# (rdfs:label) and its common job titles (spf:industryCommonJobTitles). Every")
    w("# CROSS-CLASS link (transferable technical/interpersonal skills, the weak")
    w("# industry-shapes-X family) is DEFERRED; the \"Transitioning into ...\" columns")
    w("# are self-referential and hold no signal. See the schema's JOB INDUSTRY")
    w("# ATTRIBUTES note.")
    w("")
    w(f"@prefix spf:  <{ns}> .")
    w("@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .")
    w("@prefix owl:  <http://www.w3.org/2002/07/owl#> .")
    w("")
    w("#################################################################")
    w(f"#  Job industries ({len(rows)})")
    w("#################################################################")
    n_prose = 0
    for r in rows:
        name = ws(r[NAMECOL])
        parts = ["a spf:JobIndustry", f'rdfs:label "{ttl_str(name)}"@en']
        for col, propn in PROSE:
            parts.append(f'{propn} "{ttl_str(prose(r.get(col)))}"@en')
            n_prose += 1
        w(f"spf:{IRI_PREFIX}-{slug(name)} " + " ;\n    ".join(parts) + " .")
        w("")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(out) + "\n", encoding="utf-8")

    print("OK — wrote " + str(args.out) + f" (source read as {enc})")
    print(f"  job industries:    {len(rows)}")
    print(f"  written fields:    {n_prose}")


if __name__ == "__main__":
    main()
