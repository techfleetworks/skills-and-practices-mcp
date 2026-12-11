#!/usr/bin/env python3
"""
Build the Stakeholder A-Box (data/stakeholders.ttl) from the framework source CSV
(upstream: techfleetworks/skills-and-practices-framework):
  stakeholders.csv -> the stakeholders, each with its own name and two cross-class
  context links (deliverables received, workshops taken part in).

In the built graph each stakeholder carries:
  - rdfs:label   <- "Name"           (every row)
  - rdfs:comment <- "Stakeholder Description"
                                      (OPTIONAL: blank for all 5 rows today, so no
                                       comment is written; the column exists, so a
                                       later rebuild captures it with no code change)

Two cross-class CONTEXT links are added as of 0.30.0, both OWNED on the stakeholder
side (the source lists them on the stakeholder row):

  - DELIVERABLES ("Deliverables", 7 edges). REUSE the existing serves-family
    property spf:deliverableServesStakeholder (Deliverable -> Stakeholder). The
    stakeholder<->deliverable relationship already has one owner in the schema
    (sentence 2 of the source matrix, "deliverables are handed to stakeholders as
    the value of the work", is that property's definition; the stakeholder column is
    the same relationship, sentence 1, "stakeholders receive and judge the
    deliverables"), so no new property is minted. The triples are stored in the
    property's declared direction (deliverable -> stakeholder); the reverse
    spf:servedBy is free via owl:inverseOf and is NOT stored. SINGLE-SOURCE:
    deliverables.csv has no stakeholder column, so there is nothing to mirror.

  - WORKSHOPS ("Workshops", 57 edges). NEW spf:stakeholderParticipatesInWorkshop
    (Stakeholder -> Workshop); the reverse spf:workshopInvolvesStakeholder is free
    via owl:inverseOf and is NOT stored. A second source copy, workshops."Who Takes
    Part", AGREES exactly today and is used only to MIRROR-check the owned link,
    never written. A disagreement means the owned fact has two stories, so the build
    stops.

STILL DEFERRED, by decision (see the schema's STAKEHOLDER ATTRIBUTES note): the
company-type link ("Relevant Company Types"); its other copy, company_type.
"Stakeholders", is already owned by company_type.csv (0.29.0) and the two agree.

Single source: nothing here is derived; every triple is written once from the
stakeholder-owned source, and every reverse is free via owl:inverseOf.

File identity: this source has NO "Data Type" column (unlike the company-type and
job-specialization sources), so there is no Data Type discriminator to gate on.
File identity is guarded instead by requiring the stakeholder-specific
"Stakeholder Description" column, whose presence no other source CSV shares.

Fail-closed: a missing input, an unparsable schema or one missing the class or a
written property with the shape this generator depends on, a header-only file, a
missing consumed column, a row with data but a blank name, a name that gives an
empty slug, two names that collide to one slug, a deliverable / workshop value that
does not resolve to a built individual, a "Who Takes Part" value that is not a known
stakeholder, or a WORKSHOP MIRROR mismatch is an ERROR (exit 1) before anything is
written. The one write happens only after every check passes. (A blank description
is LEGITIMATE — every row carries one today — so it is not gated.)

Run:  python tools/build_stakeholder_instances.py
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
DEFAULT_OUT = REPO_ROOT / "data" / "stakeholders.ttl"
DEFAULT_DELIVERABLES_TTL = REPO_ROOT / "data" / "deliverables.ttl"
DEFAULT_WORKSHOPS_TTL = REPO_ROOT / "data" / "workshops.ttl"

SRC_CSV = "stakeholders.csv"

NAMECOL = "Name"
DESC_COL = "Stakeholder Description"      # -> rdfs:comment (optional); also file-identity guard
DELIV_COL = "Deliverables"               # -> deliverable link (owned, reuses serves family)
WS_COL = "Workshops"                     # -> workshop link (owned)

CLS = "Stakeholder"
IRI_PREFIX = "stakeholder"

# Deliverables REUSE an existing serves-family property (Deliverable -> Stakeholder),
# so the triple subject is the deliverable. Workshops use a new stakeholder-owned
# property (Stakeholder -> Workshop).
DELIV_PROP = "deliverableServesStakeholder"       # Deliverable -> Stakeholder (reused)
WS_PROP = "stakeholderParticipatesInWorkshop"     # Stakeholder -> Workshop (new)

# Mirror source for the workshop link (the second copy; read only, never written).
WS_SRC_CSV = "workshops.csv"
WS_NAMECOL = "Workshop Name"
WS_REV_COL = "Who Takes Part"             # workshops.csv: which stakeholders take part

CONSUMED = [NAMECOL, DESC_COL, DELIV_COL, WS_COL]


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


def split_cell(cell):
    """Split a list cell. The source wraps any item that itself contains a comma in
    double quotes (e.g. a workshop whose name has commas), so a naive comma split
    would shatter it. Parse the cell as one CSV record to honour that inner quoting."""
    cell = (cell or "").strip()
    if not cell:
        return []
    return [p.strip() for p in next(csv.reader([cell])) if p.strip()]


def local(iri):
    return str(iri).rsplit("#", 1)[-1]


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
    """Confirm the class and both written link properties exist with the SHAPE this
    generator depends on, read from the schema. Dies on drift.
      - spf:deliverableServesStakeholder: object property, domain Deliverable,
        range Stakeholder (its range is on the serves super-property).
      - spf:stakeholderParticipatesInWorkshop: object property, domain Stakeholder,
        range Workshop."""
    NS = Namespace(ns)
    g = Graph()
    try:
        g.parse(data=schema_path.read_text(encoding="utf-8"), format="turtle")
    except Exception as e:
        die(f"could not parse schema {schema_path}: {e}")
    if (NS[CLS], RDF.type, OWL.Class) not in g:
        die(f"schema does not declare spf:{CLS} as an owl:Class")

    # deliverable link (reused serves-family property). It is typed only via its
    # super-property spf:serves (the schema's style for the serves sub-properties),
    # so check the chain: it is a sub-property of serves, serves is the object
    # property and carries the range, and the sub-property pins the domain.
    if (NS[DELIV_PROP], RDFS.subPropertyOf, NS["serves"]) not in g:
        die(f"spf:{DELIV_PROP} must be rdfs:subPropertyOf spf:serves")
    if (NS["serves"], RDF.type, OWL.ObjectProperty) not in g:
        die("schema does not declare spf:serves as an owl:ObjectProperty")
    if (NS[DELIV_PROP], RDFS.domain, NS["Deliverable"]) not in g:
        die(f"spf:{DELIV_PROP} must have rdfs:domain spf:Deliverable")
    if (NS["serves"], RDFS.range, NS[CLS]) not in g:
        die(f"spf:serves must have rdfs:range spf:{CLS}")

    # workshop link (new stakeholder-owned property)
    if (NS[WS_PROP], RDF.type, OWL.ObjectProperty) not in g:
        die(f"schema does not declare spf:{WS_PROP} as an owl:ObjectProperty")
    if (NS[WS_PROP], RDFS.domain, NS[CLS]) not in g:
        die(f"spf:{WS_PROP} must have rdfs:domain spf:{CLS}")
    if (NS[WS_PROP], RDFS.range, NS["Workshop"]) not in g:
        die(f"spf:{WS_PROP} must have rdfs:range spf:Workshop")


def load_individuals(ttl_path, cls, ns):
    """Valid link targets: the individuals of `cls` in a BUILT sibling A-Box file,
    read by rdflib parse (not line-regex) so a reformat cannot silently shrink the
    set. Returns their local names (e.g. 'deliverable-affinity-map')."""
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src-dir", type=Path, default=SRC_DIR,
                    help="folder holding stakeholders.csv and workshops.csv")
    ap.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--deliverables-ttl", type=Path, default=DEFAULT_DELIVERABLES_TTL)
    ap.add_argument("--workshops-ttl", type=Path, default=DEFAULT_WORKSHOPS_TTL)
    args = ap.parse_args()

    src = args.src_dir / SRC_CSV
    workshops_csv = args.src_dir / WS_SRC_CSV
    for p in (src, workshops_csv, args.schema,
              args.deliverables_ttl, args.workshops_ttl):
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

    # Valid link targets (the owned truth in the built sibling A-Box files).
    deliverable_locals = load_individuals(args.deliverables_ttl, "Deliverable", ns)
    workshop_locals = load_individuals(args.workshops_ttl, "Workshop", ns)

    # --- gates: run every check before writing anything ------------------------
    seen_slug = {}
    # deliverable link stores Deliverable -> Stakeholder, so key the edge that way.
    deliv_edges = set()   # (deliverable slug, stakeholder slug)
    ws_pairs = set()      # (stakeholder slug, workshop slug)
    for r in rows:
        name = ws(r[NAMECOL])
        sl = slug(name)
        if not sl:
            die(f"stakeholder name '{name}' produces an empty slug")
        if sl in seen_slug:
            die(f"two stakeholders collide to one slug '{IRI_PREFIX}-{sl}': "
                f"'{seen_slug[sl]}' and '{name}'")
        seen_slug[sl] = name
        # referential integrity: every named deliverable / workshop must resolve to
        # a built individual (an unresolvable value would be silently dropped from
        # the mirror comparison, so reject it here instead).
        for dn in split_cell(r.get(DELIV_COL)):
            if f"deliverable-{slug(ws(dn))}" not in deliverable_locals:
                die(f"stakeholder '{name}' lists unknown deliverable '{ws(dn)}'")
            deliv_edges.add((slug(ws(dn)), sl))
        for wn in split_cell(r.get(WS_COL)):
            if f"workshop-{slug(ws(wn))}" not in workshop_locals:
                die(f"stakeholder '{name}' lists unknown workshop '{ws(wn)}'")
            ws_pairs.add((sl, slug(ws(wn))))

    stk_slugs = set(seen_slug)

    # --- MIRROR gate: workshop link. stakeholder side == workshops.csv side. -------
    ws_rows, _ = read_csv_rows(workshops_csv, WS_NAMECOL)
    if WS_REV_COL not in (ws_rows[0] if ws_rows else {}):
        die(f"{WS_SRC_CSV} is missing the mirror column '{WS_REV_COL}'")
    mirror_ws = {(slug(ws(stk)), slug(ws(w[WS_NAMECOL])))
                 for w in ws_rows for stk in split_cell(w.get(WS_REV_COL))}
    # The workshops.csv column names stakeholders; fail closed if it names a
    # stakeholder this file does not define (it would be dropped from the compare).
    unknown_stk = {s for (s, _w) in mirror_ws if s not in stk_slugs}
    if unknown_stk:
        die(f"{WS_SRC_CSV} '{WS_REV_COL}' names unknown stakeholder(s): "
            f"{sorted(unknown_stk)}")
    only_owner = ws_pairs - mirror_ws
    only_mirror = mirror_ws - ws_pairs
    if only_owner or only_mirror:
        die(f"WORKSHOP MIRROR mismatch: {len(only_owner)} pair(s) only on the "
            f"stakeholder side, {len(only_mirror)} only on the workshop side. "
            f"The owned link has two stories. examples owner-only={sorted(only_owner)[:3]} "
            f"mirror-only={sorted(only_mirror)[:3]}")

    # --- emit Turtle -----------------------------------------------------------
    out = []
    w = out.append
    w("# Skills and Practices Framework — Stakeholder-class instance data (A-Box)")
    w("#")
    w("# GENERATED FILE. Do not edit by hand. Rebuild with:")
    w("#   python tools/build_stakeholder_instances.py")
    w("# Source: stakeholders.csv (framework data). References the schema by namespace.")
    w("#")
    w("# Each stakeholder stores its name (rdfs:label) and, when present, its")
    w("# description (rdfs:comment; blank for all 5 rows today, so none is written).")
    w("# Two cross-class links it OWNS are also built:")
    w("#   spf:deliverableServesStakeholder (Deliverable -> Stakeholder, reused serves")
    w('#                                     family) from the source\'s "Deliverables".')
    w("#                                     Stored deliverable-subject, written once;")
    w("#                                     single-source (no deliverables.csv copy).")
    w("#   spf:stakeholderParticipatesInWorkshop (Stakeholder -> Workshop) from")
    w('#                                     "Workshops". Both reverses are free via')
    w("#                                     owl:inverseOf and are NOT stored. The")
    w('#                                     workshop link\'s second copy (workshops.csv')
    w('#                                     "Who Takes Part") is used only to')
    w("#                                     mirror-check it, never written.")
    w("# The company-type link is still DEFERRED (see the schema's STAKEHOLDER note).")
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
        sl = slug(name)
        parts = ["a spf:Stakeholder", f'rdfs:label "{ttl_str(name)}"@en']
        desc = ws(r.get(DESC_COL))
        if desc:
            parts.append(f'rdfs:comment "{ttl_str(desc)}"@en')
            n_desc += 1
        wsl = sorted(dict.fromkeys(
            f"spf:workshop-{slug(ws(wn))}" for wn in split_cell(r.get(WS_COL))))
        if wsl:
            parts.append(f"spf:{WS_PROP} {' , '.join(wsl)}")
        w(f"spf:{IRI_PREFIX}-{sl} " + " ;\n    ".join(parts) + " .")
        w("")

    # Deliverable -> Stakeholder edges (reused serves-family property). The subject is
    # the deliverable (the property's declared direction); the fact is owned by the
    # stakeholder source, so it lives in this file. Written once; spf:servedBy free.
    if deliv_edges:
        w("#################################################################")
        w(f"#  Deliverable -> Stakeholder  (spf:{DELIV_PROP}, {len(deliv_edges)} edges)")
        w("#  Owned by the stakeholder source (stakeholders.\"Deliverables\"); stored in")
        w("#  the property's declared direction. The reverse spf:servedBy is not stored.")
        w("#################################################################")
        by_deliv = {}
        for dsl, ssl in deliv_edges:
            by_deliv.setdefault(dsl, []).append(f"spf:{IRI_PREFIX}-{ssl}")
        for dsl in sorted(by_deliv):
            tgts = " , ".join(sorted(dict.fromkeys(by_deliv[dsl])))
            w(f"spf:deliverable-{dsl} spf:{DELIV_PROP} {tgts} .")
            w("")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(out) + "\n", encoding="utf-8")

    print("OK — wrote " + str(args.out) + f" (source read as {enc})")
    print(f"  stakeholders:        {len(rows)}")
    print(f"  descriptions:        {n_desc} (of {len(rows)}; blank is legitimate)")
    print(f"  deliverable links:   {len(deliv_edges):>4} (deliverable -> stakeholder, all resolve; single-source)")
    print(f"  workshop links:      {len(ws_pairs):>4} (stakeholder -> workshop, all resolve)")
    print(f"  workshop mirror:     {len(ws_pairs)} pairs agree on both sides")


if __name__ == "__main__":
    main()
