#!/usr/bin/env python3
"""
Build the Milestone A-Box (data/milestones.ttl) from the framework source CSV
(upstream: techfleetworks/skills-and-practices-framework):
  milestones.csv -> the milestones, each with its own written facts and a
  learn-more link.

This pass models each milestone's own written facts and the milestone ordering.
In the built graph each milestone carries:
  - rdfs:label             <- "Milestone Name"
  - rdfs:comment           <- "Milestone Description"
  - spf:milestoneImportance <- "Why Is This Milestone Important?"
  - spf:milestoneWhenToDo   <- "When Should You Do This Milestone In Projects?"
  - rdfs:seeAlso           <- the URL in "Where Can I Learn More?" (the URL is
                              labelled once with the text before it)
All three written fields are always present in the source, so each fails closed
on a blank.

ORDERING (0.18.0): the sequenced milestones are linked by
spf:milestonePrecedesMilestone, ONE edge per adjacent pair only. spf:precedes is
transitive with a clean inverse (spf:follows), so the reasoner derives every
non-adjacent pair and the reverse; only the immediate edges are stored (derive,
don't store). The rank is read from the source's "Milestone Order" column, and
the "Should Be Done Before"/"Should Be Done After" columns are cross-checked
against that rank and FAIL CLOSED on any disagreement, so an inconsistent
re-export cannot silently produce a wrong order. The "All Milestones" aggregate
(order 0) sits outside the sequence and gets no edge.

DEFERRED, by decision (see the schema's MILESTONE ATTRIBUTES note): every
cross-class link (deliverables, skills, practices, activities, the RACI roles
named as job functions and as team functions, and the projects, project phases,
project types, and workshops a milestone appears in). Several of those target
classes are not built yet. The splash image is not stored; the "affects other
milestones" column is empty.

Single source: nothing here is derived or mirrored; every triple is the
milestone's own fact, written once. The learn-more URL is labelled once per URL.

Fail-closed: a missing input, an unparsable schema or one missing the class or a
written property with the shape this generator depends on, a header-only file, a
missing column, a row whose "Data Type" is not "Milestone", a row with data but a
blank name, a name that gives an empty slug, two names that collide to one slug, a
blank written field, or a learn-more cell with no http(s) URL is an ERROR (exit 1)
before anything is written. The one write happens only after every check passes.

Run:  python tools/build_milestone_instances.py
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
DEFAULT_OUT = REPO_ROOT / "data" / "milestones.ttl"

SRC_CSV = "milestones.csv"

NAMECOL = "Milestone Name"
DTYPE_COL = "Data Type"
DTYPE_EXPECTED = "Milestone"
LEARN_COL = "Where Can I Learn More?"

# Ordering columns. The rank is the owner; before/after are cross-checked against it.
ORDER_COL = "Milestone Order"
BEFORE_COL = "Should Be Done Before"
AFTER_COL = "Should Be Done After"
# A milestone at this rank is the non-sequenced aggregate (outside the chain).
AGG_RANK = "0"

CLS = "Milestone"

# The ordering object-property this generator writes (checked for shape in the schema).
ORDER_PROP = "milestonePrecedesMilestone"

# (csv column, predicate) for the written fields; the description reuses rdfs:comment.
PROSE = [
    ("Milestone Description", "rdfs:comment"),
    ("Why Is This Milestone Important?", "spf:milestoneImportance"),
    ("When Should You Do This Milestone In Projects?", "spf:milestoneWhenToDo"),
]
# The schema properties this generator writes (checked for shape in the schema).
PROSE_PROPS = ["milestoneImportance", "milestoneWhenToDo"]

CONSUMED = [NAMECOL, DTYPE_COL, LEARN_COL, ORDER_COL, BEFORE_COL, AFTER_COL] + [c for c, _ in PROSE]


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


def parse_learn_more(cell):
    cell = ws(cell)
    m = re.search(r"(https?://\S+)", cell)
    if not m:
        return (None, None)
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
    # The ordering property must be a Milestone->Milestone sub-property of the
    # ordering super-property spf:precedes (which the schema types as the object
    # property; sub-properties inherit the type, as the schema declares them).
    if (NS[ORDER_PROP], RDFS.subPropertyOf, NS["precedes"]) not in g:
        die(f"schema does not declare spf:{ORDER_PROP} as rdfs:subPropertyOf spf:precedes")
    if (NS["precedes"], RDF.type, OWL.ObjectProperty) not in g:
        die("schema does not declare spf:precedes as an owl:ObjectProperty")
    if (NS[ORDER_PROP], RDFS.domain, NS[CLS]) not in g:
        die(f"spf:{ORDER_PROP} must have rdfs:domain spf:{CLS}")
    if (NS[ORDER_PROP], RDFS.range, NS[CLS]) not in g:
        die(f"spf:{ORDER_PROP} must have rdfs:range spf:{CLS}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src-dir", type=Path, default=SRC_DIR,
                    help="folder holding milestones.csv")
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
            die(f"milestone name '{name}' produces an empty slug")
        if sl in seen_slug:
            die(f"two milestones collide to one slug 'milestone-{sl}': "
                f"'{seen_slug[sl]}' and '{name}'")
        seen_slug[sl] = name
        dtype = ws(r.get(DTYPE_COL))
        if dtype != DTYPE_EXPECTED:
            die(f"milestone '{name}': '{DTYPE_COL}' is '{dtype}', expected '{DTYPE_EXPECTED}' "
                f"(wrong source file, or a mis-typed row)")
        for col, _prop in PROSE:
            if not prose(r.get(col)):
                die(f"milestone '{name}': blank '{col}' (a required written field)")
        label, url = parse_learn_more(r.get(LEARN_COL))
        if not url:
            die(f"milestone '{name}': '{LEARN_COL}' has no http(s) URL: "
                f"'{ws(r.get(LEARN_COL))[:80]}'")
        if url_label.setdefault(url, label) != label:
            # one label per URL; the first non-empty wins, a later different one is a conflict
            die(f"learn-more URL {url} is labelled two ways: "
                f"'{url_label[url]}' and '{label}'")

    # --- ordering gates: rank is the owner, before/after cross-checked ----------
    # "Milestone Order" is the authoritative rank. The non-sequenced aggregate
    # carries rank AGG_RANK and must sit outside the chain. The before/after
    # columns are redundant and are cross-checked against the rank; any
    # disagreement fails closed, so an inconsistent re-export cannot slip through.
    rowby = {ws(r[NAMECOL]): r for r in rows}
    seq = []          # (rank:int, name) for sequenced milestones (rank >= 1)
    aggregates = []   # names outside the sequence (rank AGG_RANK)
    for r in rows:
        name = ws(r[NAMECOL])
        rank = ws(r.get(ORDER_COL))
        if rank == AGG_RANK:
            aggregates.append(name)
            if ws(r.get(BEFORE_COL)) or ws(r.get(AFTER_COL)):
                die(f"milestone '{name}' has order {AGG_RANK} (aggregate) but a non-empty "
                    f"'{BEFORE_COL}'/'{AFTER_COL}'; an aggregate must sit outside the sequence")
            continue
        if not rank.isdigit():
            die(f"milestone '{name}': '{ORDER_COL}' is '{rank}', not a non-negative integer")
        seq.append((int(rank), name))
    if not seq:
        die(f"no sequenced milestones (every row has order {AGG_RANK})")
    ranks = sorted(rank for rank, _ in seq)
    if ranks != list(range(1, len(seq) + 1)):
        die(f"'{ORDER_COL}' is not a clean 1..{len(seq)} sequence (a tie, gap, or duplicate): "
            f"ranks {ranks}")
    ordered = [name for _rank, name in sorted(seq)]   # milestone names, in rank order
    known = set(rowby)
    for i, name in enumerate(ordered):
        exp_after = ordered[i - 1] if i > 0 else ""                  # immediate predecessor
        exp_before = ordered[i + 1] if i < len(ordered) - 1 else ""  # immediate successor
        got_before = ws(rowby[name].get(BEFORE_COL))
        got_after = ws(rowby[name].get(AFTER_COL))
        for col, val in ((AFTER_COL, got_after), (BEFORE_COL, got_before)):
            if val and val not in known:
                die(f"milestone '{name}': '{col}' names '{val}', which is not a known milestone")
        if got_after != exp_after:
            die(f"milestone '{name}': '{AFTER_COL}' is '{got_after}' but the rank order puts "
                f"'{exp_after}' immediately before it")
        if got_before != exp_before:
            die(f"milestone '{name}': '{BEFORE_COL}' is '{got_before}' but the rank order puts "
                f"'{exp_before}' immediately after it")

    # --- emit Turtle -----------------------------------------------------------
    out = []
    w = out.append
    w("# Skills and Practices Framework — Milestone-class instance data (A-Box)")
    w("#")
    w("# GENERATED FILE. Do not edit by hand. Rebuild with:")
    w("#   python tools/build_milestone_instances.py")
    w("# Source: milestones.csv (framework data). References the schema by namespace.")
    w("#")
    w("# This pass stores each milestone's OWN written facts and the milestone")
    w("# ordering (spf:milestonePrecedesMilestone, immediate edges only; the")
    w("# transitive closure and the reverse direction are DERIVED, not stored).")
    w("# Every CROSS-CLASS link (deliverables, skills, practices, activities, RACI")
    w("# roles, projects, project phases, project types, workshops) is DEFERRED;")
    w("# see the schema's MILESTONE ATTRIBUTES note.")
    w("")
    w(f"@prefix spf:  <{ns}> .")
    w("@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .")
    w("@prefix owl:  <http://www.w3.org/2002/07/owl#> .")
    w("")
    w("#################################################################")
    w(f"#  Milestones ({len(rows)})")
    w("#################################################################")
    n_prose = 0
    for r in rows:
        name = ws(r[NAMECOL])
        parts = ["a spf:Milestone", f'rdfs:label "{ttl_str(name)}"@en']
        for col, prop in PROSE:
            parts.append(f'{prop} "{ttl_str(prose(r.get(col)))}"@en')
            n_prose += 1
        _label, url = parse_learn_more(r.get(LEARN_COL))
        parts.append(f"rdfs:seeAlso <{url}>")
        w(f"spf:milestone-{slug(name)} " + " ;\n    ".join(parts) + " .")
        w("")

    w("#################################################################")
    w("#  Learn-more links, labelled once per URL")
    w("#################################################################")
    for url in sorted(url_label):
        w(f'<{url}> rdfs:label "{ttl_str(url_label[url])}"@en .')

    w("")
    w("#################################################################")
    w(f"#  Ordering: {len(ordered)} sequenced milestones, {len(ordered) - 1} immediate edges")
    w("#  spf:precedes is transitive with inverse spf:follows, so every non-adjacent")
    w("#  pair and the reverse direction are DERIVED by the reasoner, not stored.")
    w("#  Outside the sequence (no edge): " + (", ".join(aggregates) if aggregates else "(none)"))
    w("#################################################################")
    for a, b in zip(ordered, ordered[1:]):
        w(f"spf:milestone-{slug(a)} spf:milestonePrecedesMilestone spf:milestone-{slug(b)} .")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(out) + "\n", encoding="utf-8")

    print("OK — wrote " + str(args.out) + f" (source read as {enc})")
    print(f"  milestones:        {len(rows)}")
    print(f"  written fields:    {n_prose}")
    print(f"  learn-more URLs:   {len(url_label)} (labelled once each)")
    print(f"  ordering edges:    {len(ordered) - 1} ({' -> '.join(ordered)})")
    print(f"  outside sequence:  {len(aggregates)} ({', '.join(aggregates) or 'none'})")


if __name__ == "__main__":
    main()
