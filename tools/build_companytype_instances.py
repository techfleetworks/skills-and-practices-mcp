#!/usr/bin/env python3
"""
Build the Company Type A-Box (data/company-types.ttl) from the framework source CSV
(upstream: techfleetworks/skills-and-practices-framework):
  company_type.csv -> the company types, each with its own name and two context
  links (key deliverables, stakeholders).

This pass models each company type's OWN written facts: its name (rdfs:label) and,
as of 0.29.0, two cross-class CONTEXT links that company_type.csv OWNS:
  - spf:companyTypeKeyDeliverable        <- "Key Project Deliverables for This
                                            Environment" (CompanyType -> Deliverable)
  - spf:companyTypeWorksWithStakeholder  <- "Stakeholders" (CompanyType -> Stakeholder)

The source has NO per-row description ("Work Type Description" is empty for every
row), so no rdfs:comment is written (the class-level definition lives in the schema).

Single source: both links are written ONCE from the company-type side. Their
reverses (spf:deliverableKeyForCompanyType, spf:stakeholderRelevantToCompanyType)
are free via owl:inverseOf and are NOT stored. Each link has a SECOND source copy
that AGREES exactly today; it is used only to MIRROR-check the owned link, never
written:
  - deliverables.csv "Company Type" mirrors the deliverable link.
  - stakeholders.csv "Relevant Company Types" mirrors the stakeholder link.
A disagreement means the owned fact has two stories, so the build stops.

Fail-closed: a missing input, an unparsable schema or one missing the class or a
written property with the shape this generator depends on, a header-only file, a
missing column, a row whose "Data Type" is not "Company Type", a row with data but
a blank name, a name that gives an empty slug, two names that collide to one slug,
a deliverable / stakeholder value that does not resolve to a built individual, or a
MIRROR mismatch on either link is an ERROR (exit 1) before anything is written. The
one write happens only after every check passes.

Run:  python tools/build_companytype_instances.py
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
DEFAULT_OUT = REPO_ROOT / "data" / "company-types.ttl"
DEFAULT_DELIVERABLES_CSV = SRC_DIR / "deliverables.csv"
DEFAULT_DELIVERABLES_TTL = REPO_ROOT / "data" / "deliverables.ttl"
DEFAULT_STAKEHOLDERS_CSV = SRC_DIR / "stakeholders.csv"
DEFAULT_STAKEHOLDERS_TTL = REPO_ROOT / "data" / "stakeholders.ttl"

SRC_CSV = "company_type.csv"

NAMECOL = "Name"
DTYPE_COL = "Data Type"
DTYPE_EXPECTED = "Company Type"
DELIV_COL = "Key Project Deliverables for This Environment"   # -> Deliverable link (owned)
STAKE_COL = "Stakeholders"                                    # -> Stakeholder link (owned)

CLS = "CompanyType"
IRI_PREFIX = "company-type"

DELIV_PROP = "companyTypeKeyDeliverable"           # CompanyType -> Deliverable
STAKE_PROP = "companyTypeWorksWithStakeholder"     # CompanyType -> Stakeholder
# (property, expected range class) checked for shape in the schema.
LINK_PROPS = [(DELIV_PROP, "Deliverable"), (STAKE_PROP, "Stakeholder")]

# Mirror sources (the second copy of each owned link; read only, never written).
DELIV_NAMECOL = "Deliverable Name"
DELIV_REV_COL = "Company Type"                 # deliverables.csv: which company type(s)
STAKE_NAMECOL = "Name"
STAKE_REV_COL = "Relevant Company Types"       # stakeholders.csv: which company type(s)

CONSUMED = [NAMECOL, DTYPE_COL, DELIV_COL, STAKE_COL]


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
    generator depends on (object property, domain CompanyType, range the link's
    class), read from the schema. Dies on drift."""
    NS = Namespace(ns)
    g = Graph()
    try:
        g.parse(data=schema_path.read_text(encoding="utf-8"), format="turtle")
    except Exception as e:
        die(f"could not parse schema {schema_path}: {e}")
    if (NS[CLS], RDF.type, OWL.Class) not in g:
        die(f"schema does not declare spf:{CLS} as an owl:Class")
    for prop, rng in LINK_PROPS:
        if (NS[prop], RDF.type, OWL.ObjectProperty) not in g:
            die(f"schema does not declare spf:{prop} as an owl:ObjectProperty")
        if (NS[prop], RDFS.domain, NS[CLS]) not in g:
            die(f"spf:{prop} must have rdfs:domain spf:{CLS}")
        if (NS[prop], RDFS.range, NS[rng]) not in g:
            die(f"spf:{prop} must have rdfs:range spf:{rng}")


def load_individuals(ttl_path, cls, ns):
    """Valid link targets: the individuals of `cls` in a BUILT sibling A-Box file,
    read by rdflib parse (not line-regex) so a reformat cannot silently shrink the
    set. Returns their local names (e.g. 'deliverable-business-plan')."""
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
                    help="folder holding company_type.csv, deliverables.csv, stakeholders.csv")
    ap.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--deliverables-ttl", type=Path, default=DEFAULT_DELIVERABLES_TTL)
    ap.add_argument("--stakeholders-ttl", type=Path, default=DEFAULT_STAKEHOLDERS_TTL)
    args = ap.parse_args()

    src = args.src_dir / SRC_CSV
    deliverables_csv = args.src_dir / "deliverables.csv"
    stakeholders_csv = args.src_dir / "stakeholders.csv"
    for p in (src, deliverables_csv, stakeholders_csv, args.schema,
              args.deliverables_ttl, args.stakeholders_ttl):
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
    stakeholder_locals = load_individuals(args.stakeholders_ttl, "Stakeholder", ns)

    # --- gates: run every check before writing anything ------------------------
    seen_slug = {}
    deliv_pairs = set()   # (company-type slug, deliverable slug)
    stake_pairs = set()   # (company-type slug, stakeholder slug)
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
        # referential integrity: every named deliverable / stakeholder must resolve
        # to a built individual (an unresolvable value would be silently dropped
        # from the mirror comparison, so reject it here instead).
        for dn in split_list(r.get(DELIV_COL)):
            if f"deliverable-{slug(ws(dn))}" not in deliverable_locals:
                die(f"company type '{name}' lists unknown deliverable '{ws(dn)}'")
            deliv_pairs.add((sl, slug(ws(dn))))
        for sn in split_list(r.get(STAKE_COL)):
            if f"stakeholder-{slug(ws(sn))}" not in stakeholder_locals:
                die(f"company type '{name}' lists unknown stakeholder '{ws(sn)}'")
            stake_pairs.add((sl, slug(ws(sn))))

    ct_slugs = set(seen_slug)

    # --- MIRROR gate 1: deliverable link. company_type side == deliverables.csv side. ---
    deliv_rows, _ = read_csv_rows(deliverables_csv, DELIV_NAMECOL)
    if DELIV_REV_COL not in (deliv_rows[0] if deliv_rows else {}):
        die(f"deliverables.csv is missing the mirror column '{DELIV_REV_COL}'")
    mirror_deliv = {(slug(ws(ct)), slug(ws(d[DELIV_NAMECOL])))
                    for d in deliv_rows for ct in split_list(d.get(DELIV_REV_COL))}
    # The deliverables.csv column names company types; restrict to those we know,
    # and fail closed if it names a company type this file does not define.
    unknown_ct = {ct for (ct, _d) in mirror_deliv if ct not in ct_slugs}
    if unknown_ct:
        die(f"deliverables.csv '{DELIV_REV_COL}' names unknown company type(s): "
            f"{sorted(unknown_ct)}")
    only_owner = deliv_pairs - mirror_deliv
    only_mirror = mirror_deliv - deliv_pairs
    if only_owner or only_mirror:
        die(f"DELIVERABLE MIRROR mismatch: {len(only_owner)} pair(s) only on the "
            f"company-type side, {len(only_mirror)} only on the deliverable side. "
            f"The owned link has two stories. examples owner-only={sorted(only_owner)[:3]} "
            f"mirror-only={sorted(only_mirror)[:3]}")

    # --- MIRROR gate 2: stakeholder link. company_type side == stakeholders.csv side. ---
    stake_rows, _ = read_csv_rows(stakeholders_csv, STAKE_NAMECOL)
    if STAKE_REV_COL not in (stake_rows[0] if stake_rows else {}):
        die(f"stakeholders.csv is missing the mirror column '{STAKE_REV_COL}'")
    mirror_stake = {(slug(ws(ct)), slug(ws(s[STAKE_NAMECOL])))
                    for s in stake_rows for ct in split_list(s.get(STAKE_REV_COL))}
    unknown_ct2 = {ct for (ct, _s) in mirror_stake if ct not in ct_slugs}
    if unknown_ct2:
        die(f"stakeholders.csv '{STAKE_REV_COL}' names unknown company type(s): "
            f"{sorted(unknown_ct2)}")
    only_owner2 = stake_pairs - mirror_stake
    only_mirror2 = mirror_stake - stake_pairs
    if only_owner2 or only_mirror2:
        die(f"STAKEHOLDER MIRROR mismatch: {len(only_owner2)} pair(s) only on the "
            f"company-type side, {len(only_mirror2)} only on the stakeholder side. "
            f"The owned link has two stories. examples owner-only={sorted(only_owner2)[:3]} "
            f"mirror-only={sorted(only_mirror2)[:3]}")

    # --- emit Turtle -----------------------------------------------------------
    out = []
    w = out.append
    w("# Skills and Practices Framework — Company Type-class instance data (A-Box)")
    w("#")
    w("# GENERATED FILE. Do not edit by hand. Rebuild with:")
    w("#   python tools/build_companytype_instances.py")
    w("# Source: company_type.csv (framework data). References the schema by namespace.")
    w("#")
    w("# Each company type stores its name (rdfs:label) and two context links it OWNS:")
    w("#   spf:companyTypeKeyDeliverable       (-> Deliverable, from the source's")
    w("#                                        \"Key Project Deliverables for This")
    w("#                                        Environment\")")
    w("#   spf:companyTypeWorksWithStakeholder (-> Stakeholder, from \"Stakeholders\")")
    w("# Both reverses are free via owl:inverseOf and are NOT stored. The source's")
    w("# \"Work Type Description\" column is blank for every row, so no rdfs:comment is")
    w("# written. Each link's second source copy (deliverables.csv \"Company Type\",")
    w("# stakeholders.csv \"Relevant Company Types\") is used only to mirror-check the")
    w("# owned link, never written.")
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
        sl = slug(name)
        delivs = sorted(dict.fromkeys(
            f"spf:deliverable-{slug(ws(dn))}" for dn in split_list(r.get(DELIV_COL))))
        stakes = sorted(dict.fromkeys(
            f"spf:stakeholder-{slug(ws(sn))}" for sn in split_list(r.get(STAKE_COL))))
        lines = [f"spf:{IRI_PREFIX}-{sl} a spf:CompanyType ;",
                 f'    rdfs:label "{ttl_str(name)}"@en ;']
        lines.append(f"    spf:{DELIV_PROP} {' , '.join(delivs)} ;")
        lines.append(f"    spf:{STAKE_PROP} {' , '.join(stakes)} .")
        out.extend(lines)
        w("")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(out) + "\n", encoding="utf-8")

    print("OK — wrote " + str(args.out) + f" (source read as {enc})")
    print(f"  company types:        {len(rows)}")
    print(f"  key-deliverable links:{len(deliv_pairs):>4} (company type -> deliverable, all resolve)")
    print(f"  stakeholder links:    {len(stake_pairs):>4} (company type -> stakeholder, all resolve)")
    print(f"  deliverable mirror:   {len(deliv_pairs)} pairs agree on both sides")
    print(f"  stakeholder mirror:   {len(stake_pairs)} pairs agree on both sides")


if __name__ == "__main__":
    main()
