#!/usr/bin/env python3
"""
Build the Tool A-Box (data/tools.ttl) from the framework source CSV
(upstream: techfleetworks/skills-and-practices-framework):
  tools.csv -> the tools, each with its own name, description, category, features,
  direct competitors, and its homepage and docs as web resources.

This pass models each tool's OWN written facts only. In the built graph each tool
carries:
  - rdfs:label               <- "Tool Name"                 (required)
  - rdfs:comment             <- "Tool Description"           (required)
  - spf:toolCategory         <- "Category"                   (required)
  - spf:toolFeatures         <- "Tool Features"              (required)
  - spf:toolDirectCompetitors<- "Tool Direct Competitors"    (optional, 12/17)
  - rdfs:seeAlso             <- "Tool URL" (homepage)        (optional, 12/17)
  - rdfs:seeAlso             <- "Where Can I Learn More?"    (optional, 12/17)
The four required fields are present for every row and fail closed on a blank; the
optional fields are emitted only when the source cell is non-blank.

DEFERRED, by decision (see the schema's TOOL ATTRIBUTES note): the tool's logo
image ("Tool Logo") and every CROSS-CLASS link — the activities it is used for
("Common Tasks Using the Tool" -> spf:activityUsesTool), the roles that use it
("Roles" -> JobFunction), the deliverables it helps make ("Deliverables"), and the
reverse duties."Unique Required Tools" -> Tool. Each is its own later pass with its
own single-source analysis, so none is stored here.

Single source: nothing here is derived or mirrored; every triple is the tool's own
fact, written once. The spf:Tool class already lives in the schema.

Fail-closed: a missing input, an unparsable schema or one missing the class or a
written property with the shape this generator depends on, a header-only file, a
missing column, a row whose "Data Type" is not "Tool", a row with data but a blank
name, a name that gives an empty slug, two names that collide to one slug, a blank
required field, a learn-more or homepage cell that is non-blank but holds no http(s)
URL, or one URL labelled two different ways is an ERROR (exit 1) before anything is
written. The one write happens only after every check passes.

Run:  python tools/build_tool_instances.py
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
DEFAULT_OUT = REPO_ROOT / "data" / "tools.ttl"

SRC_CSV = "tools.csv"

NAMECOL = "Tool Name"
DTYPE_COL = "Data Type"
DTYPE_EXPECTED = "Tool"

CLS = "Tool"
IRI_PREFIX = "tool"

# (csv column, predicate) for the written fields. The description reuses rdfs:comment.
PROSE_REQUIRED = [
    ("Tool Description", "rdfs:comment"),
    ("Category", "spf:toolCategory"),
    ("Tool Features", "spf:toolFeatures"),
]
PROSE_OPTIONAL = [
    ("Tool Direct Competitors", "spf:toolDirectCompetitors"),
]
# The web-resource columns, emitted as rdfs:seeAlso URI nodes (optional).
URL_COLS = ["Tool URL", "Where Can I Learn More?"]
# The schema datatype properties this generator writes (checked for shape).
PROSE_PROPS = ["toolCategory", "toolFeatures", "toolDirectCompetitors"]

CONSUMED = ([NAMECOL, DTYPE_COL]
            + [c for c, _ in PROSE_REQUIRED]
            + [c for c, _ in PROSE_OPTIONAL]
            + URL_COLS)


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


def parse_url(cell):
    """Return (label, url) for a web-resource cell, or (None, None) if blank.
    A non-blank cell with no http(s) URL is a caller-side error."""
    cell = ws(cell)
    if not cell:
        return (None, None)
    m = re.search(r"(https?://\S+)", cell)
    if not m:
        return ("", None)  # non-blank but no URL -> caller dies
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
    for prop in PROSE_PROPS:
        if (NS[prop], RDF.type, OWL.DatatypeProperty) not in g:
            die(f"schema does not declare spf:{prop} as an owl:DatatypeProperty")
        if (NS[prop], RDFS.domain, NS[CLS]) not in g:
            die(f"spf:{prop} must have rdfs:domain spf:{CLS}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src-dir", type=Path, default=SRC_DIR,
                    help="folder holding tools.csv")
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
    url_label = {}
    for r in rows:
        name = ws(r[NAMECOL])
        sl = slug(name)
        if not sl:
            die(f"tool name '{name}' produces an empty slug")
        if sl in seen_slug:
            die(f"two tools collide to one slug '{IRI_PREFIX}-{sl}': "
                f"'{seen_slug[sl]}' and '{name}'")
        seen_slug[sl] = name
        dtype = ws(r.get(DTYPE_COL))
        if dtype != DTYPE_EXPECTED:
            die(f"tool '{name}': '{DTYPE_COL}' is '{dtype}', expected '{DTYPE_EXPECTED}' "
                f"(wrong source file, or a mis-typed row)")
        for col, _prop in PROSE_REQUIRED:
            if not prose(r.get(col)):
                die(f"tool '{name}': blank '{col}' (a required written field)")
        for col in URL_COLS:
            label, url = parse_url(r.get(col))
            if label is not None and url is None:
                die(f"tool '{name}': '{col}' is non-blank but holds no http(s) URL: "
                    f"'{ws(r.get(col))[:80]}'")
            if url and url_label.setdefault(url, label) != label:
                die(f"web-resource URL {url} is labelled two ways: "
                    f"'{url_label[url]}' and '{label}'")

    # --- emit Turtle -----------------------------------------------------------
    out = []
    w = out.append
    w("# Skills and Practices Framework — Tool-class instance data (A-Box)")
    w("#")
    w("# GENERATED FILE. Do not edit by hand. Rebuild with:")
    w("#   python tools/build_tool_instances.py")
    w("# Source: tools.csv (framework data). References the schema by namespace.")
    w("#")
    w("# This pass stores each tool's OWN written facts only: its name (rdfs:label),")
    w("# description (rdfs:comment), category (spf:toolCategory), features")
    w("# (spf:toolFeatures), direct competitors (spf:toolDirectCompetitors), and its")
    w("# homepage and docs as rdfs:seeAlso web resources. The logo image and every")
    w("# CROSS-CLASS link (activities, roles, deliverables, and the reverse")
    w("# duties.\"Unique Required Tools\") are DEFERRED; see the schema's TOOL")
    w("# ATTRIBUTES note.")
    w("")
    w(f"@prefix spf:  <{ns}> .")
    w("@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .")
    w("@prefix owl:  <http://www.w3.org/2002/07/owl#> .")
    w("")
    w("#################################################################")
    w(f"#  Tools ({len(rows)})")
    w("#################################################################")
    n_prose = 0
    n_url = 0
    for r in rows:
        name = ws(r[NAMECOL])
        parts = ["a spf:Tool", f'rdfs:label "{ttl_str(name)}"@en']
        for col, propn in PROSE_REQUIRED:
            parts.append(f'{propn} "{ttl_str(prose(r.get(col)))}"@en')
            n_prose += 1
        for col, propn in PROSE_OPTIONAL:
            val = prose(r.get(col))
            if val:
                parts.append(f'{propn} "{ttl_str(val)}"@en')
                n_prose += 1
        for col in URL_COLS:
            _label, url = parse_url(r.get(col))
            if url:
                parts.append(f"rdfs:seeAlso <{url}>")
                n_url += 1
        w(f"spf:{IRI_PREFIX}-{slug(name)} " + " ;\n    ".join(parts) + " .")
        w("")

    # Only label a web resource when the source gives a real label (text before the
    # URL). The source cells here are bare URLs, so a self-label (<url> label "<url>")
    # would be vacuous; omit it, and omit the section when nothing is labelled.
    labelled = [u for u in sorted(url_label) if url_label[u] and url_label[u] != u]
    if labelled:
        w("#################################################################")
        w("#  Web resources with a source-given label, one per URL")
        w("#################################################################")
        for url in labelled:
            w(f'<{url}> rdfs:label "{ttl_str(url_label[url])}"@en .')
        w("")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(out) + "\n", encoding="utf-8")

    print("OK — wrote " + str(args.out) + f" (source read as {enc})")
    print(f"  tools:             {len(rows)}")
    print(f"  written fields:    {n_prose}")
    print(f"  web resources:     {n_url} ({len(url_label)} distinct URLs)")


if __name__ == "__main__":
    main()
