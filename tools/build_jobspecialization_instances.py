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

Two cross-class CONTEXT links are built, each OWNED on the specialization side (the
source lists it on the specialization row) and each defined once in the LINKS table:

  - ACTIVITIES ("Specialization Tasks", 146 edges, added 0.32.0). NEW
    spf:specializationFocusesOnActivity (JobSpecialization -> Activity). A second
    source copy, activities."Associated Job Specializations", AGREES exactly today
    (146=146) and is used only to MIRROR-check the owned link.
  - PROJECT TYPES ("Project Types", 59 edges, added 0.33.0). NEW
    spf:specializationInvolvedInProjectType (JobSpecialization -> ProjectType). A
    second source copy, project_types."Key Specializations Involved", AGREES exactly
    today (59=59) and is used only to MIRROR-check the owned link.

For each link the reverse direction is free via owl:inverseOf and is NOT stored
(inverse-once), the mirror copy is never written, and a disagreement means the owned
fact has two stories, so the build stops. These links connect the previously isolated
specialization class into the central spine.

STILL DEFERRED, by decision (see the schema's JOB SPECIALIZATION ATTRIBUTES note):
the remaining cross-class links. The source carries roles/positions in THREE
disagreeing columns ("Roles", "Roles 2", "Related Tech Fleet Positions"). The schema
already declares the other specialization cross-class properties; they stay
unpopulated until a later pass settles the role modeling.

Single source: the own facts and each link are written once from the specialization-
owned source; a link's reverse is free via owl:inverseOf, and its second source copy
is only mirror-checked, never written.

Fail-closed: a missing input, an unparsable schema or one missing the class or a
written property with the shape this generator depends on, a header-only file, a
missing column, a row whose "Data Type" is not "Job Specialization", a row with
data but a blank name, a name that gives an empty slug, two names that collide to
one slug, a link value that does not resolve to a built target individual, a mirror
column that names a specialization this file does not define, or a MIRROR mismatch on
any link is an ERROR (exit 1) before anything is written. The one write happens only
after every check passes. (A blank unique-description and a blank category are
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
DEFAULT_ACTIVITIES_TTL = REPO_ROOT / "data" / "activities.ttl"
DEFAULT_PROJECT_TYPES_TTL = REPO_ROOT / "data" / "project-types.ttl"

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

# Cross-class links, each OWNED on the specialization side and MIRROR-checked against
# a second source copy (the target's own column) that must agree exactly. The reverse
# direction is free via owl:inverseOf and is NEVER stored (inverse-once). Each link:
#   prop         the stored object property (JobSpecialization -> target)
#   owner_col    the specialization-row column that owns the edge
#   target_cls   the range class; individuals live in a built sibling A-Box
#   target_pref  the target individual IRI prefix (so IRI = {pref}-{slug(name)})
#   ttl_arg      the CLI arg holding that sibling A-Box path
#   mirror_csv   the target's own source file (the second copy; read only)
#   mirror_name  the target-name column in mirror_csv
#   mirror_rev   the mirror column that lists specializations
#   label        the human tag used in mirror/referential error messages
LINKS = [
    dict(prop="specializationFocusesOnActivity", owner_col="Specialization Tasks",
         target_cls="Activity", target_pref="activity", ttl_arg="activities_ttl",
         mirror_csv="activities.csv", mirror_name="Activity Name",
         mirror_rev="Associated Job Specializations", label="ACTIVITY"),
    dict(prop="specializationInvolvedInProjectType", owner_col="Project Types",
         target_cls="ProjectType", target_pref="project-type", ttl_arg="project_types_ttl",
         mirror_csv="export - Project Types.csv", mirror_name="Project Type",
         mirror_rev="Key Specializations Involved", label="PROJECT TYPE"),
]

CONSUMED = [NAMECOL, DTYPE_COL, DESC_COL, CAT_COL] + [lk["owner_col"] for lk in LINKS]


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


def split_cell(cell):
    """Split a list cell as one CSV record, so an item that itself contains a comma
    and is double-quoted by the source (e.g. an activity name with a comma) is kept
    whole instead of shattered on the inner comma."""
    cell = (cell or "").strip()
    if not cell:
        return []
    return [p.strip() for p in next(csv.reader([cell])) if p.strip()]


def local(iri):
    return str(iri).rsplit("#", 1)[-1]


def load_individuals(ttl_path, cls, ns):
    """Valid link targets: the individuals of `cls` in a BUILT sibling A-Box file,
    read by rdflib parse (not line-regex) so a reformat cannot silently shrink the
    set. Returns their local names (e.g. 'activity-market-research')."""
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


def owner_edges(rows, link, target_locals):
    """(specialization slug, target slug) pairs the specialization row OWNS, from the
    link's owner column. Fail closed if a named target does not resolve to a built
    individual (an unresolvable value would be silently dropped from the mirror
    compare, hiding a real mismatch)."""
    edges = set()
    for r in rows:
        sp = slug(ws(r[NAMECOL]))
        for tn in split_cell(r.get(link["owner_col"])):
            tslug = slug(ws(tn))
            if f'{link["target_pref"]}-{tslug}' not in target_locals:
                die(f"job specialization '{ws(r[NAMECOL])}' lists unknown "
                    f"{link['label'].lower()} '{ws(tn)}'")
            edges.add((sp, tslug))
    return edges


def mirror_edges(mirror_rows, link, js_slugs):
    """(specialization slug, target slug) pairs the TARGET side claims, from the
    mirror column (the second source copy). Fail closed on a missing mirror column or
    a specialization this file does not define (it would be dropped from the
    compare)."""
    if link["mirror_rev"] not in (mirror_rows[0] if mirror_rows else {}):
        die(f"{link['mirror_csv']} is missing the mirror column '{link['mirror_rev']}'")
    edges = {(slug(ws(s)), slug(ws(m[link["mirror_name"]])))
             for m in mirror_rows for s in split_cell(m.get(link["mirror_rev"]))}
    unknown = {s for (s, _t) in edges if s not in js_slugs}
    if unknown:
        die(f"{link['mirror_csv']} '{link['mirror_rev']}' names unknown "
            f"specialization(s): {sorted(unknown)}")
    return edges


def check_mirror(owner, mirror, link):
    """The owned link and its second copy must agree exactly, or the owned fact has
    two stories and the build stops."""
    only_owner = owner - mirror
    only_mirror = mirror - owner
    if only_owner or only_mirror:
        side = link["label"].lower()
        die(f"{link['label']} MIRROR mismatch: {len(only_owner)} pair(s) only on the "
            f"specialization side, {len(only_mirror)} only on the {side} side. "
            f"The owned link has two stories. examples owner-only={sorted(only_owner)[:3]} "
            f"mirror-only={sorted(only_mirror)[:3]}")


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
    # each cross-class link is a stored object property, specialization -> target
    for lk in LINKS:
        prop = lk["prop"]
        if (NS[prop], RDF.type, OWL.ObjectProperty) not in g:
            die(f"schema does not declare spf:{prop} as an owl:ObjectProperty")
        if (NS[prop], RDFS.domain, NS[CLS]) not in g:
            die(f"spf:{prop} must have rdfs:domain spf:{CLS}")
        if (NS[prop], RDFS.range, NS[lk["target_cls"]]) not in g:
            die(f"spf:{prop} must have rdfs:range spf:{lk['target_cls']}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src-dir", type=Path, default=SRC_DIR,
                    help="folder holding job_specializations.csv and the link mirror CSVs")
    ap.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--activities-ttl", type=Path, default=DEFAULT_ACTIVITIES_TTL)
    ap.add_argument("--project-types-ttl", type=Path, default=DEFAULT_PROJECT_TYPES_TTL)
    args = ap.parse_args()

    src = args.src_dir / SRC_CSV
    link_ttl = {lk["prop"]: getattr(args, lk["ttl_arg"]) for lk in LINKS}
    link_csv = {lk["prop"]: args.src_dir / lk["mirror_csv"] for lk in LINKS}
    for p in [src, args.schema, *link_ttl.values(), *link_csv.values()]:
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

    # --- spec-level gates: slug validity, collisions, and file identity ---------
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
    js_slugs = set(seen_slug)

    # --- per-link gates: referential + mirror, before writing anything ----------
    # edges[prop] = {specialization slug -> set of target slugs}, for emit.
    edges = {}
    link_count = {}
    for lk in LINKS:
        targets = load_individuals(link_ttl[lk["prop"]], lk["target_cls"], ns)
        owner = owner_edges(rows, lk, targets)
        mirror_rows, _ = read_csv_rows(link_csv[lk["prop"]], lk["mirror_name"])
        mirror = mirror_edges(mirror_rows, lk, js_slugs)
        check_mirror(owner, mirror, lk)
        by_spec = {}
        for sp, tgt in owner:
            by_spec.setdefault(sp, set()).add(tgt)
        edges[lk["prop"]] = by_spec
        link_count[lk["prop"]] = len(owner)

    # --- emit Turtle -----------------------------------------------------------
    out = []
    w = out.append
    w("# Skills and Practices Framework — Job Specialization-class instance data (A-Box)")
    w("#")
    w("# GENERATED FILE. Do not edit by hand. Rebuild with:")
    w("#   python tools/build_jobspecialization_instances.py")
    w("# Source: job_specializations.csv (framework data). References the schema by namespace.")
    w("#")
    w("# This stores each specialization's OWN written facts: its name (rdfs:label),")
    w("# what makes it unique (rdfs:comment, present for 20 of 23), and its broad tech")
    w("# job category (spf:specializationTechJobCategory, a short tag, multi-valued")
    w("# where a specialization spans two; 3 rows carry none). It also OWNS two")
    w("# cross-class links, each from a specialization-side column and each mirror-")
    w("# checked against the target's own column (the reverse is free via owl:inverseOf")
    w("# and is NOT stored, and the mirror copy is never written):")
    w('#   spf:specializationFocusesOnActivity (-> Activity) from "Specialization Tasks"')
    w('#   spf:specializationInvolvedInProjectType (-> ProjectType) from "Project Types"')
    w("# The remaining cross-class links (roles/positions in three disagreeing columns)")
    w("# stay DEFERRED. See the schema's JOB SPECIALIZATION note.")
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
        sl = slug(name)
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
        for lk in LINKS:
            tgt_iris = sorted(f'spf:{lk["target_pref"]}-{t}'
                              for t in edges[lk["prop"]].get(sl, ()))
            if tgt_iris:
                parts.append(f'spf:{lk["prop"]} {" , ".join(tgt_iris)}')
        w(f"spf:{IRI_PREFIX}-{sl} " + " ;\n    ".join(parts) + " .")
        w("")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(out) + "\n", encoding="utf-8")

    print("OK — wrote " + str(args.out) + f" (source read as {enc})")
    print(f"  job specializations: {len(rows)}")
    print(f"  descriptions:        {n_desc} (of {len(rows)}; blank is legitimate)")
    print(f"  tech job categories: {n_cat} value(s) across the specializations")
    for lk in LINKS:
        n = link_count[lk["prop"]]
        tgt = lk["target_cls"]
        print(f"  {lk['label'].lower()} links: {n:>4} (specialization -> {tgt}, "
              f"all resolve, mirror agrees)")


if __name__ == "__main__":
    main()
