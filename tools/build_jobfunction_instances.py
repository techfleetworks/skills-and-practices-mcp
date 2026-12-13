#!/usr/bin/env python3
"""
Generate data/job-functions.ttl (the Job Function-class instance data, A-Box) from
the framework source CSV (upstream: techfleetworks/skills-and-practices-framework):
  job_functions.csv -> 11 job functions, their description + "enjoy it if" prose,
                       the other job titles they go by, and their owned links.

References the schema (ontology/spf-ontology.ttl) by namespace (read_namespace).

Single-source discipline, enforced here:
  * The ONE OWNED link, written once from the job-function side (inverse free via
    owl:inverseOf):
      - "Associated Duties" -> spf:jobFunctionComprisesDuty (a job function is made
        up of the duties it owns; reuses the composition family)
  * Everything else about a job function is DERIVED by property chain in the schema,
    not stored, and all of it flows from those duties:
      - spf:jobFunctionRequiresActivity (0.36.0): the duties' Responsible and
        Accountable activities. The framework's "Required Activities" is itself a
        lookup through the duties, so storing it would store a rollup that can drift;
        it is derived instead and that source column is left unconsumed.
      - spf:jobFunctionInvolvesPractice: the practices involved in those required
        activities, derived straight from the duty data; its "Practices" source
        column is likewise left unconsumed.
      - spf:jobFunctionRequiresSkill, spf:jobFunctionFoundationalSkill, and
        spf:jobFunctionProducesDeliverable: exact ROLLUPS of facts owned elsewhere.
        Their source columns ("Skills Required for the Role", "Foundational Skills",
        "Responsible Deliverables") are exact, so before dropping each the generator
        PROVES the chain reproduces it (gate 5), then it is not written. (This is the
        Deliverable 0.10.0 faithfulness pattern.)
    The chains are NOT restated in this file: the generator reads each column-backed
    derived property's owl:propertyChainAxiom from the schema, so the schema is their
    single owner. The activity and practice derivations are not column-backed (there
    is no faithful source column to prove against, since the definition is the duty
    R+A set), so they are owned entirely by the schema chains and not handled here.

Fail-closed checks run before anything is written (exit non-zero, write nothing):
  1. required prose: name, description, and the "enjoy it if" field non-empty, and
     at least one alternate job title.
  2. source shape: every consumed column is present in the CSV header, no row with
     data has a blank name, no name gives an empty slug, and no two rows share a slug.
  3. referential integrity: every owned-link value resolves to an individual of the
     right class (Duty) in the built A-Box; an unresolvable value stops
     the build, it is never silently dropped.
  4. every job function has >=1 duty.
  5. derivation faithfulness, for each of the three column-backed derived columns:
     the schema declares exactly one two-link property chain for the derived
     property, and its first link is the owned link written here (a missing,
     repointed, or extra chain stops the build); every stored value resolves to an
     individual of the right class; and the stored set equals the set that chain
     derives. A mismatch names the differing values.

Known limit: list cells are split on commas, so an alternate job title that itself
contains a comma would be split in two. No title or label in the source does today.

There is no per-instance learn-more column in job_functions.csv, so no rdfs:seeAlso
is emitted (unlike earlier classes).

Run:  python tools/build_jobfunction_instances.py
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
DEFAULT_JOBFUNCTIONS = SRC_DIR / "job_functions.csv"
DEFAULT_SKILLS_TTL = REPO_ROOT / "data" / "skills.ttl"
DEFAULT_PRACTICES_TTL = REPO_ROOT / "data" / "practices.ttl"
DEFAULT_ACTIVITIES_TTL = REPO_ROOT / "data" / "activities.ttl"
DEFAULT_DELIVERABLES_TTL = REPO_ROOT / "data" / "deliverables.ttl"
DEFAULT_DUTIES_TTL = REPO_ROOT / "data" / "duties.ttl"
DEFAULT_SCHEMA = REPO_ROOT / "ontology" / "spf-ontology.ttl"
DEFAULT_OUT = REPO_ROOT / "data" / "job-functions.ttl"

NAMECOL = "Job Function"

# (csv column, predicate) for the prose fields; description reuses rdfs:comment.
PROSE = [
    ("Job Function Description", "rdfs:comment"),
    ("You May Like This Job Function If...", "spf:jobFunctionEnjoyIf"),
]
ALT_TITLE_COL = "Other Job Titles You May See in the World"

# (csv column, predicate, target-kind) for the owned object links. Just one: the
# duties a job function comprises. Its activities, skills, deliverables, and
# practices are all DERIVED from those duties in the schema (see DERIVED and the
# module docstring), so none is stored here.
LINKS = [
    ("Associated Duties", "spf:jobFunctionComprisesDuty", "duty"),
]

# Columns verified (gate 5) but NOT emitted, because a single two-link property
# chain from spf:jobFunctionComprisesDuty derives them exactly: (stored column,
# target kind, derived property). The chain itself is read from the schema
# (read_chains), never restated here.
# NOT listed here, and so left as unconsumed source columns:
#   * "Required Activities" -> spf:jobFunctionRequiresActivity, and "Practices" ->
#     spf:jobFunctionInvolvesPractice. Both are derived in the schema from the
#     duties' Responsible+Accountable activities (two chains each, and for practice
#     a three-link chain), not from a faithful source column, so there is nothing to
#     prove-and-drop here; the schema owns them outright.
DERIVED = [
    ("Skills Required for the Role", "skill", "jobFunctionRequiresSkill"),
    ("Foundational Skills", "skill", "jobFunctionFoundationalSkill"),
    ("Responsible Deliverables", "deliverable", "jobFunctionProducesDeliverable"),
]

KINDS = {"skill": "Skill", "practice": "Practice", "activity": "Activity",
         "deliverable": "Deliverable", "duty": "Duty"}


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


def local(iri):
    return str(iri).rsplit("#", 1)[-1]


def read_chains(schema_path, ns):
    """Read each DERIVED property's chain from the schema's own
    owl:propertyChainAxiom. Returns {derived property: (base column, base kind,
    second-link predicate)}. Dies unless the property has exactly one chain, of
    exactly two links, whose first link is an owned link this generator writes."""
    NS = Namespace(ns)
    g = Graph()
    g.parse(data=schema_path.read_text(encoding="utf-8"), format="turtle")
    owned = {prop.split(":", 1)[1]: (col, kind) for col, prop, kind in LINKS}
    chains = {}
    for _col, _kind, derived_prop in DERIVED:
        found = [tuple(local(x) for x in g.items(lst))
                 for lst in g.objects(NS[derived_prop], OWL.propertyChainAxiom)]
        if len(found) != 1 or len(found[0]) != 2:
            die(f"schema must declare exactly one two-link property chain for "
                f"spf:{derived_prop} (found {found or 'none'})")
        first, second = found[0]
        if first not in owned:
            die(f"schema chain for spf:{derived_prop} starts at spf:{first}, which is "
                f"not an owned link written here ({', '.join(sorted(owned))})")
        chains[derived_prop] = (*owned[first], second)
    return chains


def load_world(ttl_paths, ns, second_links):
    """Load every individual and the derivation maps from the built A-Box.
    Returns (sets, maps): sets[kind] is the set of local names of that class;
    maps[predicate] maps a subject local name to the set of object local names,
    for each second-link predicate the schema's chains name. Nothing loaded here
    is written; it only validates links and proves the derivations."""
    NS = Namespace(ns)
    g = Graph()
    for p in ttl_paths:
        g.parse(data=Path(p).read_text(encoding="utf-8"), format="turtle")
    sets = {kind: {local(s) for s in g.subjects(RDF.type, NS[cls])} for kind, cls in KINDS.items()}
    for kind, s in sets.items():
        if not s:
            die(f"no spf:{KINDS[kind]} individuals found in the built A-Box")
    maps = {}
    for pred in sorted(second_links):
        m = {}
        for s, _, o in g.triples((None, NS[pred], None)):
            m.setdefault(local(s), set()).add(local(o))
        if not m:
            die(f"no spf:{pred} triples found in the built A-Box (its chain would be vacuous)")
        maps[pred] = m
    return sets, maps


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--job-functions-csv", type=Path, default=DEFAULT_JOBFUNCTIONS)
    ap.add_argument("--skills-ttl", type=Path, default=DEFAULT_SKILLS_TTL)
    ap.add_argument("--practices-ttl", type=Path, default=DEFAULT_PRACTICES_TTL)
    ap.add_argument("--activities-ttl", type=Path, default=DEFAULT_ACTIVITIES_TTL)
    ap.add_argument("--deliverables-ttl", type=Path, default=DEFAULT_DELIVERABLES_TTL)
    ap.add_argument("--duties-ttl", type=Path, default=DEFAULT_DUTIES_TTL)
    ap.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()

    ttl_paths = (args.skills_ttl, args.practices_ttl, args.activities_ttl,
                 args.deliverables_ttl, args.duties_ttl)
    for p in (args.job_functions_csv, *ttl_paths, args.schema):
        if not p.exists():
            die(f"input not found: {p}")

    ns = read_namespace(args.schema)
    jfs, enc = read_csv_rows(args.job_functions_csv, NAMECOL)
    if not jfs:
        die("no job functions found in source")
    consumed = ([NAMECOL, ALT_TITLE_COL] + [c for c, _ in PROSE]
                + [c for c, _, _ in LINKS] + [d[0] for d in DERIVED])
    absent = [c for c in consumed if c not in jfs[0]]
    if absent:
        die("source is missing consumed column(s) (renamed or removed?): " + ", ".join(absent))
    chains = read_chains(args.schema, ns)
    sets, maps = load_world(ttl_paths, ns, {c[2] for c in chains.values()})

    def localname(val, kind):
        return f"{kind}-{slug(val)}"

    def resolves(val, kind):
        return localname(val, kind) in sets[kind]

    def names(s):
        return ", ".join(sorted(s)) or "none"

    missing = []        # gate 1: prose / alternate titles
    empty_link = []     # gate 4: an owned link that is empty for some job function
    unfaithful = []     # gate 5: derivation != stored column
    seen_slug = {}
    refs_checked = 0
    emitted_links = 0
    title_total = 0
    derived_counts = {d[2]: 0 for d in DERIVED}

    for r in jfs:
        name = ws(r[NAMECOL])
        sl = slug(name)
        if not sl:
            die(f"job function name '{name}' produces an empty slug")
        if sl in seen_slug:
            die(f"duplicate job function: '{name}' and '{seen_slug[sl]}' both -> spf:job-function-{sl}")
        seen_slug[sl] = name
        for col, _prop in PROSE:
            if not ws(r.get(col)):
                missing.append(f"{name}: empty '{col}'")
        titles = list(dict.fromkeys(ws(t) for t in split_list(r.get(ALT_TITLE_COL))))
        if not titles:
            missing.append(f"{name}: no '{ALT_TITLE_COL}'")
        title_total += len(titles)
        for col, _prop, kind in LINKS:
            vals = split_list(r.get(col))
            if not vals:
                empty_link.append(f"{name}: no '{col}'")
            for v in vals:
                if not resolves(v, kind):
                    die(f"job function '{name}' column '{col}' references unknown {kind} '{ws(v)}'")
                refs_checked += 1
            emitted_links += len({slug(v) for v in vals})

        # gate 5: each derived column == what its property chain derives
        for col, kind, derived_prop in DERIVED:
            base_col, base_kind, pred = chains[derived_prop]
            derived = set()
            for b in {localname(v, base_kind) for v in split_list(r.get(base_col))}:
                derived |= maps[pred].get(b, set())
            stored = set()
            for v in split_list(r.get(col)):
                if not resolves(v, kind):
                    die(f"job function '{name}' column '{col}' references unknown {kind} '{ws(v)}'")
                stored.add(localname(v, kind))
            if stored != derived:
                unfaithful.append(f"{name} / '{col}': stored-not-derived [{names(stored - derived)}], "
                                  f"derived-not-stored [{names(derived - stored)}]")
            derived_counts[derived_prop] += len(derived)

    if missing:
        die("missing prose or alternate titles: " + "; ".join(missing))
    if empty_link:
        die("job functions missing a required owned link: " + "; ".join(empty_link))
    if unfaithful:
        die("derivation NOT faithful (a property chain would not reproduce its stored "
            "source column): " + "; ".join(unfaithful))

    # --- emit Turtle ---
    out = []
    w = out.append
    w("# Skills and Practices Framework — Job Function-class instance data (A-Box)")
    w("#")
    w("# GENERATED FILE. Do not edit by hand. Rebuild with:")
    w("#   python tools/build_jobfunction_instances.py")
    w("# Source: job_functions.csv (framework data). References the schema by namespace.")
    w("#")
    w("# Single source: the one owned link (the duties a job function comprises) is")
    w("# written once from the job-function side; the inverse is free via owl:inverseOf.")
    w("# A job function's required ACTIVITIES (its duties' Responsible+Accountable),")
    w("# required SKILLS, foundational SKILLS, DELIVERABLES, and PRACTICES are NOT stored:")
    w("# all are derived by property chain from those duties. The skill/deliverable")
    w("# rollups were proven at build time to equal their source columns before those")
    w("# columns were dropped; activities and practices are owned by the schema chains.")
    w("# Cross-class links (tools,")
    w("# specializations, project types, milestones, workshops, methodologies, company")
    w("# types, job industries, peer job functions) are DEFERRED to those classes.")
    w("")
    w(f"@prefix spf:  <{ns}> .")
    w("@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .")
    w("@prefix owl:  <http://www.w3.org/2002/07/owl#> .")
    w("")
    w("#################################################################")
    w(f"#  Job Functions ({len(jfs)})")
    w("#################################################################")
    for r in jfs:
        name = ws(r[NAMECOL])
        iri = f"spf:job-function-{slug(name)}"
        lines = [f"{iri} a spf:JobFunction ;",
                 f'    rdfs:label "{ttl_str(name)}"@en ;']
        for col, prop in PROSE:
            lines.append(f'    {prop} "{ttl_str(ws(r.get(col)))}"@en ;')
        titles = list(dict.fromkeys(ws(t) for t in split_list(r.get(ALT_TITLE_COL))))
        joined = " , ".join(f'"{ttl_str(t)}"@en' for t in titles)
        lines.append(f"    spf:jobFunctionAlternateTitle {joined} ;")
        for col, prop, kind in LINKS:
            items = sorted(dict.fromkeys(f"spf:{localname(v, kind)}" for v in split_list(r.get(col))))
            lines.append(f"    {prop} {' , '.join(items)} ;")
        lines[-1] = lines[-1][:-2] + " ."   # the last line always ends ' ;' (gate 4)
        out.extend(lines)
        w("")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(out) + "\n", encoding="utf-8")

    print("OK — wrote " + str(args.out) + f" (source read as {enc})")
    print(f"  job functions:           {len(jfs)}")
    print(f"  owned links:             {emitted_links} distinct ({refs_checked} refs checked, all resolve)")
    print("  derived, not stored (each proven == its source column):")
    for prop, n in derived_counts.items():
        print(f"      {prop}: {n}")
    print(f"  alternate titles:        {title_total}")
    print(f"  prose fields:            {len(jfs) * len(PROSE)} non-empty")


if __name__ == "__main__":
    main()
