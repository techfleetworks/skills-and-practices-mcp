#!/usr/bin/env python3
"""
Build the Workshop Step A-Box (data/workshop-steps.ttl) from the framework
source CSVs.

Single source of truth, the same shape as Workshop Template Sections: the
Workshop is the EXISTING object, so it OWNS which steps it has and in what order,
in its own ordered id-list in workshops.csv ("Workshop Steps"). This generator
reads membership and order FROM that list, and treats the step file's own
"Workshop" and "Order" columns as NON-authoritative mirrors that must agree
exactly (it fails closed if they drift).

In the built graph each step carries:
  - rdfs:label             <- "Step Title"
  - spf:stepOfWorkshop (functional)  <- the workshop whose list names it
  - spf:stepOrder     (xsd:integer)  <- its one-based position in that list
  - three ALWAYS-present written fields: spf:stepDoThisNow ("Do This Now"),
    spf:stepDoneWhen ("Done When"), spf:stepTimeBox ("Time Box")
  - three OPTIONAL written fields, emitted only when the source has them:
    spf:stepPrompts ("Prompts / Questions"), spf:stepOutput ("Output of This
    Step"), spf:stepTipsAndPitfalls ("Tips & Pitfalls")
The workshop side (spf:workshopHasStep) is the free owl:inverseOf and is NEVER
stored here. Order has one owner, spf:stepOrder.

Fail-closed: a missing input, a header-only file, a missing column, a blank
title or required written field, a blank mirror cell, a non-integer or duplicate
id, a section (step) no workshop lists, an id no step provides, a step listed by
two workshops, two workshop rows that merge to one name or collide to one slug, a
mirror that disagrees, or a workshop with no built individual is an ERROR (exit
1) before anything is written. The one write happens only after every check
passes.

Run:  python tools/build_workshop_step_instances.py
"""
import argparse
import csv
import re
import sys
from pathlib import Path

from rdflib import Graph, Namespace, OWL, RDF, RDFS, URIRef

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SCHEMA = REPO_ROOT / "ontology" / "spf-ontology.ttl"
DEFAULT_OUT = REPO_ROOT / "data" / "workshop-steps.ttl"
SRC_DIR = Path(r"C:/Users/morga/OneDrive/Documents/Skills and Practices Framework")

STEPS_CSV = "workshop_steps.csv"
WORKSHOPS_CSV = "workshops.csv"
WORKSHOPS_TTL = "workshops.ttl"

# Step-file columns.
ID = "id"
UID = "Workshop Step Unique ID"
WORKSHOP = "Workshop"          # mirror of membership (non-authoritative)
ORDER = "Order"               # mirror of order (non-authoritative)
TITLE = "Step Title"
# Written fields: column -> schema property local name.
PROSE_REQUIRED = {
    "Do This Now": "stepDoThisNow",
    "Done When": "stepDoneWhen",
    "Time Box": "stepTimeBox",
}
PROSE_OPTIONAL = {
    "Prompts / Questions": "stepPrompts",
    "Output of This Step": "stepOutput",
    "Tips & Pitfalls": "stepTipsAndPitfalls",
}
STEP_COLS = ([ID, UID, WORKSHOP, ORDER, TITLE]
             + list(PROSE_REQUIRED) + list(PROSE_OPTIONAL))

# Workshop-file columns (the authoritative source).
WNAME = "Workshop Name"
WLIST = "Workshop Steps"

# Schema local names this generator writes. Their SHAPE (functional, inverse) is
# read from the schema so the generator and schema cannot drift apart silently.
CLS = "WorkshopStep"
PARENT = "stepOfWorkshop"
ORDER_PROP = "stepOrder"
INVERSE = "workshopHasStep"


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


def norm_name(text):
    """A workshop name for comparison: whitespace collapsed and any surrounding
    double-quotes removed. Comma-containing names arrive quoted in the mirror."""
    return ws(text).strip('"').strip()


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
    """Confirm the class and the structural properties exist with the SHAPE this
    generator depends on, read from the schema. Returns nothing; dies on drift."""
    NS = Namespace(ns)
    g = Graph()
    try:
        g.parse(data=schema_path.read_text(encoding="utf-8"), format="turtle")
    except Exception as e:
        die(f"could not parse schema {schema_path}: {e}")
    if (NS[CLS], RDF.type, OWL.Class) not in g:
        die(f"schema does not declare spf:{CLS} as an owl:Class")
    if (NS[PARENT], RDF.type, OWL.ObjectProperty) not in g:
        die(f"schema does not declare spf:{PARENT} as an owl:ObjectProperty")
    if (NS[PARENT], RDF.type, OWL.FunctionalProperty) not in g:
        die(f"spf:{PARENT} must be owl:FunctionalProperty (a step has one workshop)")
    if (NS[PARENT], RDFS.range, NS["Workshop"]) not in g:
        die(f"spf:{PARENT} must have rdfs:range spf:Workshop")
    if (NS[PARENT], RDFS.domain, NS[CLS]) not in g:
        die(f"spf:{PARENT} must have rdfs:domain spf:{CLS}")
    if (NS[PARENT], OWL.inverseOf, NS[INVERSE]) not in g:
        die(f"spf:{PARENT} must be owl:inverseOf spf:{INVERSE}")
    if (NS[ORDER_PROP], RDF.type, OWL.DatatypeProperty) not in g:
        die(f"schema does not declare spf:{ORDER_PROP} as an owl:DatatypeProperty")
    if (NS[ORDER_PROP], RDFS.domain, NS[CLS]) not in g:
        die(f"spf:{ORDER_PROP} must have rdfs:domain spf:{CLS}")
    for prop in list(PROSE_REQUIRED.values()) + list(PROSE_OPTIONAL.values()):
        if (NS[prop], RDF.type, OWL.DatatypeProperty) not in g:
            die(f"schema does not declare spf:{prop} as an owl:DatatypeProperty")


def built_workshops(ttl_path, ns):
    NS = Namespace(ns)
    g = Graph()
    try:
        g.parse(data=ttl_path.read_text(encoding="utf-8"), format="turtle")
    except Exception as e:
        die(f"could not parse {ttl_path}: {e}")
    locals_ = {str(s)[len(ns):] for s in g.subjects(RDF.type, NS["Workshop"])
               if str(s).startswith(ns)}
    if not locals_:
        die(f"{ttl_path} types no spf:Workshop individuals (wrong or empty file?)")
    return locals_


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src-dir", type=Path, default=SRC_DIR,
                    help="folder holding workshop_steps.csv and workshops.csv")
    ap.add_argument("--data-dir", type=Path, default=REPO_ROOT / "data",
                    help="folder holding workshops.ttl (the workshops this links to)")
    ap.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()

    step_path = args.src_dir / STEPS_CSV
    wk_path = args.src_dir / WORKSHOPS_CSV
    ttl_path = args.data_dir / WORKSHOPS_TTL
    for p in (step_path, wk_path, ttl_path, args.schema):
        if not p.exists():
            die(f"input not found: {p}")

    ns = read_namespace(args.schema)
    bind_schema(args.schema, ns)
    workshop_locals = built_workshops(ttl_path, ns)

    step_rows, step_enc = read_csv_rows(step_path, UID)
    if not step_rows:
        die(f"{STEPS_CSV} has no rows")
    absent = [c for c in STEP_COLS if c not in step_rows[0]]
    if absent:
        die(f"{STEPS_CSV} is missing column(s): " + ", ".join(absent))

    wk_rows, _ = read_csv_rows(wk_path, WNAME)
    if not wk_rows:
        die(f"{WORKSHOPS_CSV} has no rows")
    for c in (WNAME, WLIST):
        if c not in wk_rows[0]:
            die(f"{WORKSHOPS_CSV} is missing column '{c}'")

    # --- the authoritative ordered id-lists, owned by the Workshop ------------
    auth = {}          # workshop name -> [step id, ...] in order
    id_owner = {}      # step id -> workshop name (exactly one)
    slug_owner = {}    # workshop slug -> workshop name (one name per IRI)
    for r in wk_rows:
        name = ws(r[WNAME])
        if name in auth:
            die(f"duplicate workshop name in {WORKSHOPS_CSV}: '{name}' "
                f"(two rows would merge and silently drop steps)")
        wslug = slug(name)
        if not wslug:
            die(f"workshop name '{name}' produces an empty slug")
        if slug_owner.get(wslug, name) != name:
            die(f"two workshops collide to one slug 'workshop-{wslug}': "
                f"'{slug_owner[wslug]}' and '{name}'")
        slug_owner[wslug] = name
        cell = r.get(WLIST) or ""
        ids = re.findall(r"\d+", cell)
        leftover = re.sub(r"[\d,\s]", "", cell)
        if leftover:
            die(f"workshop '{name}' step list has non-id text: '{cell[:80]}'")
        auth[name] = ids
        for sid in ids:
            if sid in id_owner:
                if id_owner[sid] == name:
                    die(f"workshop '{name}' lists step id {sid} more than once")
                die(f"step id {sid} is listed by two workshops: "
                    f"'{id_owner[sid]}' and '{name}'")
            id_owner[sid] = name

    # --- read steps, check content and the internal id mirror -----------------
    by_id = {}
    for r in step_rows:
        uid = ws(r[UID])
        if not re.fullmatch(r"\d+", uid):
            die(f"step '{UID}' is not a positive integer: '{uid}'")
        if ws(r[ID]) != uid:
            die(f"step id mirror disagrees: 'id'={ws(r[ID])!r} vs '{UID}'={uid!r}")
        if uid in by_id:
            die(f"duplicate step {UID}: {uid}")
        if not ws(r[TITLE]):
            die(f"step {uid}: empty '{TITLE}' (the label)")
        for col in PROSE_REQUIRED:
            if not prose(r[col]):
                die(f"step {uid}: empty required field '{col}'")
        if not norm_name(r[WORKSHOP]):
            die(f"step {uid}: empty '{WORKSHOP}' mirror")
        if not re.fullmatch(r"\d+", ws(r[ORDER])):
            die(f"step {uid}: '{ORDER}' is not a positive integer: '{ws(r[ORDER])}'")
        by_id[uid] = r

    # --- every step is listed once, every listed id has a step ----------------
    step_ids, auth_ids = set(by_id), set(id_owner)
    if step_ids != auth_ids:
        die("step file and workshop lists disagree on which steps exist: "
            f"steps no workshop lists {sorted(step_ids - auth_ids, key=int)[:5]}; "
            f"ids no step provides {sorted(auth_ids - step_ids, key=int)[:5]}")

    # --- referential integrity: each owning workshop has a built individual ---
    missing_ws = sorted({name for name in auth if auth[name]
                         and f"workshop-{slug(name)}" not in workshop_locals})
    if missing_ws:
        die("workshop(s) with steps but no built spf:Workshop in "
            f"{WORKSHOPS_TTL}: {missing_ws[:5]}")

    # --- mirrors: step.Workshop == owner, step.Order == position --------------
    mem_bad, order_bad = [], []
    for name, ids in auth.items():
        for pos, sid in enumerate(ids, start=1):
            r = by_id[sid]
            if norm_name(r[WORKSHOP]) != norm_name(name):
                mem_bad.append(f"{sid}: '{norm_name(r[WORKSHOP])}' vs owner '{name}'")
            if ws(r[ORDER]) != str(pos):
                order_bad.append(f"{sid}: Order={ws(r[ORDER])} vs position {pos}")
    if mem_bad:
        die("membership mirror disagrees (step 'Workshop' vs the workshop that "
            "lists it): " + "; ".join(mem_bad[:5]))
    if order_bad:
        die("order mirror disagrees (step 'Order' vs position in the workshop's "
            "list): " + "; ".join(order_bad[:5]))

    # --- build the triples: each step's one-based position is its order -------
    # Workshop names are unique and their slugs do not collide (checked above),
    # and step.Order was proven to equal this position, so the emitted
    # spf:stepOrder is the workshop's own ordering, one owner, no second copy.
    triples = []  # (step id, workshop slug, order, title, [(prop, value), ...])
    n_opt = 0
    for name, ids in auth.items():
        wslug = slug(name)
        for pos, sid in enumerate(ids, start=1):
            r = by_id[sid]
            fields = [(prop, prose(r[col])) for col, prop in PROSE_REQUIRED.items()]
            for col, prop in PROSE_OPTIONAL.items():
                val = prose(r[col])
                if val:
                    fields.append((prop, val))
                    n_opt += 1
            triples.append((sid, wslug, pos, ws(r[TITLE]), fields))

    # --- emit Turtle ----------------------------------------------------------
    out = []
    w = out.append
    w("# Skills and Practices Framework — Workshop Step instance data (A-Box)")
    w("#")
    w("# GENERATED FILE. Do not edit by hand. Rebuild with:")
    w("#   python tools/build_workshop_step_instances.py")
    w("# Source: workshop_steps.csv + workshops.csv (framework data).")
    w("# References the schema by namespace.")
    w("#")
    w("# Single source: the Workshop owns which steps it has and in what order, in")
    w("# its own ordered id-list in workshops.csv. Each step stores its one workshop")
    w("# (spf:stepOfWorkshop, functional) and its one-based position (spf:stepOrder);")
    w("# the workshop side (spf:workshopHasStep) is the free owl:inverseOf and is NOT")
    w("# stored. The 'Workshop' and 'Order' columns in the step file are mirrors,")
    w("# proven to agree before this was written. Three written fields are always")
    w("# present; three are written only where the source has them.")
    w("")
    w(f"@prefix spf:  <{ns}> .")
    w("@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .")
    w("")
    w("#################################################################")
    w(f"#  Workshop Steps ({len(triples)})")
    w("#################################################################")
    current = None
    for sid, wslug, pos, title, fields in triples:
        if wslug != current:
            w("")
            w(f"# {wslug}")
            current = wslug
        parts = [
            "a spf:WorkshopStep",
            f'rdfs:label "{ttl_str(title)}"@en',
            f"spf:{PARENT} spf:workshop-{wslug}",
            f"spf:{ORDER_PROP} {pos}",
        ]
        for prop, val in fields:
            parts.append(f'spf:{prop} "{ttl_str(val)}"@en')
        w(f"spf:workshop-step-{sid} " + " ;\n    ".join(parts) + " .")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(out) + "\n", encoding="utf-8")

    n_ws = len({t[1] for t in triples})
    print("OK — wrote " + str(args.out) + f" (source read as {step_enc})")
    print(f"  steps:                   {len(triples)}")
    print(f"  workshops with steps:    {n_ws}")
    print(f"  spf:{PARENT}:      {len(triples)} links (functional), inverse not stored")
    print(f"  spf:{ORDER_PROP}:             {len(triples)} positions")
    print(f"  required written fields: {len(triples) * len(PROSE_REQUIRED)}")
    print(f"  optional written fields: {n_opt} present")
    print("  mirrors agree:           Workshop = owner, Order = position in the list")


if __name__ == "__main__":
    main()
