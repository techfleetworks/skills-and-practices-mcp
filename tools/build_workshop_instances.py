#!/usr/bin/env python3
"""
Generate data/workshops.ttl (the Workshop-class instance data, A-Box) from the
framework source CSV (upstream: techfleetworks/skills-and-practices-framework):
  workshops.csv -> 35 workshops, their summary and sixteen more written fields,
                   three fixed-choice facts, three outside links, and their
                   owned links.

References the schema (ontology/spf-ontology.ttl) by namespace (read_namespace).

Single-source discipline, enforced here:
  * OWNED links written once from the workshop side (inverses free via owl:inverseOf):
      - "Practices That This Workshop Teaches" -> spf:workshopTeachesPractice
      - "What Duty Runs This Workshop?"        -> spf:workshopRunByDuty (functional:
        the schema declares it owl:FunctionalProperty, and the generator reads
        that to require exactly one value, rather than naming the column here)
      - "Deliverable the Workshop Produces"    -> spf:workshopProducesDeliverable
    Each has a mirror column on the other class's CSV (practices.csv "Workshops",
    duties.csv "Workshops - What RACI Hat Owns This Workshop?", deliverables.csv
    "Workshops"). The workshop side is the owner; the mirror is only checked
    (gate 5), never written.
  * Three fixed-choice columns point at controlled individuals the schema defines
    once (spf:TrainerFacilitation, spf:WorkshopTiming, spf:WorkshopWeek). The
    individual is found by its rdfs:label in the schema, so the list of choices
    is not restated here.
  * Two more source columns are exact ROLLUPS, so they are NOT written here. They
    are DERIVED by property chain in the schema, as spf:workshopInvolvesActivity
    ("Related Activities") and spf:workshopAppliesSkill ("Related Workshop
    Skills"). The chains are read from the schema's own owl:propertyChainAxiom,
    and the generator PROVES each reproduces its column exactly (gate 6) before
    the column is dropped.

Fail-closed checks run before anything is written (exit non-zero, write nothing):
  1. source shape: every consumed column is present in the CSV header, no row
     with data has a blank name, no name gives an empty slug, and no two rows
     share a slug.
  2. no emptied cell: every consumed cell has a value, except the cells named in
     ALLOWED_EMPTY, which are blank in the source today. An entry there that is
     no longer blank also stops the build, so the list can only shrink. A cell
     that merely lost some of its text is NOT detected.
  3. referential integrity: every practice, duty, and deliverable resolves to an
     individual of the right class in the built A-Box, and every workshop names
     exactly one duty.
  4. controlled values: every fixed-choice cell matches the label of exactly one
     individual of the right class in the schema.
  5. mirrors agree: for each owned link, the set of (workshop, target) pairs here
     equals the set the other class's CSV column gives. Text in a mirror cell
     that is not a workshop name stops the build.
  6. derivation faithfulness, for each derived column: the schema declares exactly
     one property chain for the derived property, starting at an owned link
     written here; every stored value resolves; and the stored set equals the set
     the chain derives. A mismatch names the differing values.
  7. links out are well-formed http(s) URLs.

Not modeled here, by decision: the milestone a workshop belongs to (waits for the
Milestones class), who takes part (waits for a Stakeholders class), and the
"Workshop Steps" and "Workshop Template Sections" id lists (those are their own
classes, built next).

Known limit: list cells are split on commas. Two workshop names contain commas,
so mirror cells are read by matching whole workshop names, longest first.

Run:  python tools/build_workshop_instances.py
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
DEFAULT_OUT = REPO_ROOT / "data" / "workshops.ttl"
DATA_TTLS = ["skills.ttl", "practices.ttl", "activities.ttl", "deliverables.ttl", "duties.ttl"]

NAMECOL = "Workshop Name"

# (csv column, predicate) for the written fields; the summary reuses rdfs:comment.
PROSE = [
    ("Workshop Summary", "rdfs:comment"),
    ("Workshop Pitch Statement", "spf:workshopPitch"),
    ("Workshop Goals", "spf:workshopGoals"),
    ("Why Is This Workshop Valuable?", "spf:workshopValue"),
    ("What You Need Before You Start", "spf:workshopPrerequisites"),
    ("The Core Questions You're Answering", "spf:workshopCoreQuestions"),
    ("Workshop Steps to Complete", "spf:workshopStepsToComplete"),
    ("Expected Outcomes", "spf:workshopExpectedOutcomes"),
    ('What "Done Well" Looks Like', "spf:workshopDoneWell"),
    ("Time Needed", "spf:workshopTimeNeeded"),
    ("How Often Should You Do the Workshop?", "spf:workshopFrequency"),
    ("Who Owns the Workshop?", "spf:workshopOwnership"),
    ("Common Pitfalls & Tips", "spf:workshopPitfallsAndTips"),
    ("Where to Keep the Output", "spf:workshopOutputLocation"),
    ("Additional Details", "spf:workshopAdditionalDetails"),
    ("Workshop Brief", "spf:workshopBrief"),
    ("Raw FigJam Content", "spf:workshopRawFigJamContent"),
]

# (csv column, predicate, class of the controlled individuals in the schema)
CONTROLLED = [
    ("Does a Trainer Facilitate This Workshop At Tech Fleet?", "spf:workshopTrainerFacilitation", "TrainerFacilitation"),
    ("When Does It Happen in the Project Phase?", "spf:workshopTiming", "WorkshopTiming"),
    ("What Week Does It Typically Happen In Tech Fleet Projects?", "spf:workshopTypicalWeek", "WorkshopWeek"),
]

# (csv column, predicate) for the links out.
URLS = [
    ("Public Workshop Link", "spf:workshopTemplateLink"),
    ("Example Workshop", "spf:workshopExampleLink"),
    ("Where Can I Learn More?", "rdfs:seeAlso"),
]

# (csv column, predicate, target kind, mirror file, mirror name column, mirror column)
LINKS = [
    ("Practices That This Workshop Teaches", "spf:workshopTeachesPractice", "practice",
     "practices.csv", "Practice Name", "Workshops"),
    ("What Duty Runs This Workshop?", "spf:workshopRunByDuty", "duty",
     "duties.csv", "Duty Name", "Workshops - What RACI Hat Owns This Workshop?"),
    ("Deliverable the Workshop Produces", "spf:workshopProducesDeliverable", "deliverable",
     "deliverables.csv", "Deliverable Name", "Workshops"),
]

# Columns verified (gate 6) but NOT emitted, because a property chain derives them:
# (stored column, target kind, derived property). The chain is read from the schema.
DERIVED = [
    ("Related Activities", "activity", "workshopInvolvesActivity"),
    ("Related Workshop Skills", "skill", "workshopAppliesSkill"),
]

KINDS = {"skill": "Skill", "practice": "Practice", "activity": "Activity",
         "deliverable": "Deliverable", "duty": "Duty"}

# Gate 2: the only consumed cells allowed to be blank, keyed by workshop slug.
# These are blank in the source today. (The two derived columns need no entry:
# gate 6 already requires them to equal what the chain derives, empty included.)
_NO_OUTPUT = {"Deliverable the Workshop Produces"}
_UNFINISHED = {"Workshop Steps to Complete", "Additional Details", "Example Workshop",
               "Raw FigJam Content", "Workshop Brief", "Where Can I Learn More?"}
ALLOWED_EMPTY = {
    "team-ice-breakers-workshop-template": _NO_OUTPUT,
    "agile-and-service-leadership-workshop-template": _NO_OUTPUT,
    "case-study-creation-workshop-template": _NO_OUTPUT | {"Expected Outcomes"},
    "team-agile-workshops-template": _NO_OUTPUT | {"Expected Outcomes"},
    "product-and-service-development-milestones-for-different-types-of-projects-workshop-template":
        _NO_OUTPUT | {"Expected Outcomes"},
    "backlog-management-workshop-template": {"Workshop Steps to Complete"},
    "tech-fleet-sprint-demo-slide-deck-template": {"Raw FigJam Content"},
    "brand-strategy-and-identity-workshop-template": _UNFINISHED,
    "nonprofit-strategy-definition-workshop": _UNFINISHED,
}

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
    """A written field as the source wrote it: line breaks kept (many fields are
    lists, one item per line), line endings and trailing spaces normalised."""
    lines = (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return "\n".join(line.rstrip() for line in lines).strip()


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


def read_schema(schema_path, ns):
    """From the schema: each DERIVED property's chain, and the controlled
    individuals of each CONTROLLED class keyed by label. Returns (chains,
    choices). chains[derived property] = (owned column, owned kind, [links after
    the first]); choices[class] = {label: individual local name}."""
    NS = Namespace(ns)
    g = Graph()
    try:
        g.parse(data=schema_path.read_text(encoding="utf-8"), format="turtle")
    except Exception as e:
        die(f"could not parse schema {schema_path}: {e}")
    owned = {prop.split(":", 1)[1]: (col, kind) for col, prop, kind, *_ in LINKS}
    chains = {}
    for _col, _kind, derived_prop in DERIVED:
        found = [tuple(local(x) for x in g.items(lst))
                 for lst in g.objects(NS[derived_prop], OWL.propertyChainAxiom)]
        if len(found) != 1 or len(found[0]) < 2:
            die(f"schema must declare exactly one property chain (two or more links) for "
                f"spf:{derived_prop} (found {found or 'none'})")
        first, *rest = found[0]
        if first not in owned:
            die(f"schema chain for spf:{derived_prop} starts at spf:{first}, which is "
                f"not an owned link written here ({', '.join(sorted(owned))})")
        chains[derived_prop] = (*owned[first], rest)
    functional_cols = []
    owned_prop = {prop.split(":", 1)[1]: col for col, prop, *_ in LINKS}
    for fp in g.subjects(RDF.type, OWL.FunctionalProperty):
        if local(fp) in owned_prop:
            functional_cols.append(owned_prop[local(fp)])
    choices = {}
    for _col, _prop, cls in CONTROLLED:
        by_label = {}
        for ind in g.subjects(RDF.type, NS[cls]):
            for label in g.objects(ind, RDFS.label):
                if str(label) in by_label:
                    die(f"schema gives two spf:{cls} individuals the label '{label}'")
                by_label[str(label)] = local(ind)
        if not by_label:
            die(f"schema defines no labelled spf:{cls} individuals")
        choices[cls] = by_label
    return chains, choices, sorted(functional_cols)


def load_world(ttl_paths, ns, chain_links):
    """Load every individual and the chain-link maps from the built A-Box.
    Returns (sets, maps): sets[kind] is the set of local names of that class;
    maps[predicate] maps a subject local name to the set of object local names.
    Nothing loaded here is written; it only validates links and proves the
    derivations."""
    NS = Namespace(ns)
    g = Graph()
    for p in ttl_paths:
        g.parse(data=Path(p).read_text(encoding="utf-8"), format="turtle")
    sets = {kind: {local(s) for s in g.subjects(RDF.type, NS[cls])} for kind, cls in KINDS.items()}
    for kind, s in sets.items():
        if not s:
            die(f"no spf:{KINDS[kind]} individuals found in the built A-Box")
    maps = {}
    for pred in sorted(chain_links):
        m = {}
        for s, _, o in g.triples((None, NS[pred], None)):
            m.setdefault(local(s), set()).add(local(o))
        if not m:
            die(f"no spf:{pred} triples found in the built A-Box (its chain would be vacuous)")
        maps[pred] = m
    return sets, maps


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src-dir", type=Path, default=SRC_DIR,
                    help="folder holding workshops.csv and the mirror CSVs")
    ap.add_argument("--data-dir", type=Path, default=REPO_ROOT / "data",
                    help="folder holding the built A-Box files this class links to")
    ap.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()

    src = args.src_dir / "workshops.csv"
    ttl_paths = [args.data_dir / n for n in DATA_TTLS]
    mirror_files = sorted({m[3] for m in LINKS})
    for p in (src, *ttl_paths, args.schema, *(args.src_dir / f for f in mirror_files)):
        if not p.exists():
            die(f"input not found: {p}")

    ns = read_namespace(args.schema)
    rows, enc = read_csv_rows(src, NAMECOL)
    if not rows:
        die("no workshops found in source")
    consumed = ([c for c, _ in PROSE] + [c for c, _, _ in CONTROLLED] + [c for c, _ in URLS]
                + [l[0] for l in LINKS])
    absent = [c for c in [NAMECOL] + consumed + [d[0] for d in DERIVED] if c not in rows[0]]
    if absent:
        die("source is missing consumed column(s) (renamed or removed?): " + ", ".join(absent))
    chains, choices, functional_cols = read_schema(args.schema, ns)
    sets, maps = load_world(ttl_paths, ns, {l for c in chains.values() for l in c[2]})

    def localname(val, kind):
        return f"{kind}-{slug(val)}"

    def names(s):
        return ", ".join(sorted(s)) or "none"

    # --- gates 1-4, 6, 7 per workshop -----------------------------------------
    seen_slug = {}
    empty_cells, stale_allowed, bad_choice, bad_url, unfaithful, too_many = [], [], [], [], [], []
    pairs = {l[0]: set() for l in LINKS}     # owned column -> {(workshop slug, target slug)}
    derived_counts = {d[2]: 0 for d in DERIVED}
    for r in rows:
        name = ws(r[NAMECOL])
        sl = slug(name)
        if not sl:
            die(f"workshop name '{name}' produces an empty slug")
        if sl in seen_slug:
            die(f"duplicate workshop: '{name}' and '{seen_slug[sl]}' both -> spf:workshop-{sl}")
        seen_slug[sl] = name
        for col in consumed:
            filled = bool((r.get(col) or "").strip())
            allowed = col in ALLOWED_EMPTY.get(sl, ())
            if not filled and not allowed:
                empty_cells.append(f"{name}: '{col}'")
            if filled and allowed:
                stale_allowed.append(f"{name}: '{col}'")
        for col, _prop, cls in CONTROLLED:
            if ws(r.get(col)) and ws(r.get(col)) not in choices[cls]:
                bad_choice.append(f"{name}: '{col}' = '{ws(r.get(col))}' "
                                  f"(spf:{cls} has: {', '.join(sorted(choices[cls]))})")
        for col, _prop in URLS:
            u = (r.get(col) or "").strip()
            if u and not URL_RE.fullmatch(u):
                bad_url.append(f"{name}: '{col}' = '{u[:80]}'")
        for col, _prop, kind, *_ in LINKS:
            for v in split_list(r.get(col)):
                if localname(v, kind) not in sets[kind]:
                    die(f"workshop '{name}' column '{col}' references unknown {kind} '{ws(v)}'")
                pairs[col].add((sl, slug(v)))
        for col in functional_cols:
            if len(split_list(r.get(col))) > 1:
                too_many.append(f"{name}: '{col}' = {split_list(r.get(col))}")
        for col, kind, derived_prop in DERIVED:
            base_col, base_kind, rest = chains[derived_prop]
            frontier = {localname(v, base_kind) for v in split_list(r.get(base_col))}
            for link in rest:
                frontier = set().union(*(maps[link].get(x, set()) for x in frontier))
            stored = set()
            for v in split_list(r.get(col)):
                if localname(v, kind) not in sets[kind]:
                    die(f"workshop '{name}' column '{col}' references unknown {kind} '{ws(v)}'")
                stored.add(localname(v, kind))
            if stored != frontier:
                unfaithful.append(f"{name} / '{col}': stored-not-derived [{names(stored - frontier)}], "
                                  f"derived-not-stored [{names(frontier - stored)}]")
            derived_counts[derived_prop] += len(frontier)

    if empty_cells:
        die("empty cell (each needs a value, or an ALLOWED_EMPTY entry): " + "; ".join(empty_cells))
    unknown_allowed = sorted(set(ALLOWED_EMPTY) - set(seen_slug))
    if stale_allowed or unknown_allowed:
        die("ALLOWED_EMPTY is stale, remove the entry: "
            + "; ".join(stale_allowed + [f"no workshop '{u}'" for u in unknown_allowed]))
    if bad_choice:
        die("fixed-choice value not defined in the schema: " + "; ".join(bad_choice))
    if bad_url:
        die("link is not a well-formed http(s) URL: " + "; ".join(bad_url))
    if too_many:
        die("a functional link column names more than one value: " + "; ".join(too_many))
    if unfaithful:
        die("derivation NOT faithful (a property chain would not reproduce its stored "
            "source column): " + "; ".join(unfaithful))

    # --- gate 5: mirrors agree -------------------------------------------------
    by_length = sorted(seen_slug.values(), key=len, reverse=True)
    mirror_report = []
    for col, _prop, _kind, mfile, mname, mcol in LINKS:
        mrows, _ = read_csv_rows(args.src_dir / mfile, mname)
        if not mrows:
            die(f"{mfile} has no rows")
        if mcol not in mrows[0]:
            die(f"{mfile} is missing the mirror column '{mcol}'")
        theirs = set()
        for mr in mrows:
            cell = mr.get(mcol) or ""
            for wname in by_length:
                if wname in cell:
                    theirs.add((slug(wname), slug(mr[mname])))
                    cell = cell.replace(wname, "")
            leftover = [x.strip(' "') for x in cell.split(",") if x.strip(' "')]
            if leftover:
                die(f"{mfile} '{mr[mname]}' column '{mcol}' has text that is not a "
                    f"workshop name: {leftover[:3]}")
        if theirs != pairs[col]:
            die(f"mirror disagrees for '{col}' vs {mfile} '{mcol}': "
                f"only here {sorted(pairs[col] - theirs)[:5]}, only there {sorted(theirs - pairs[col])[:5]}")
        mirror_report.append(f"{mfile} '{mcol}': {len(theirs)} pairs")

    # --- emit Turtle ----------------------------------------------------------
    out = []
    w = out.append
    w("# Skills and Practices Framework — Workshop-class instance data (A-Box)")
    w("#")
    w("# GENERATED FILE. Do not edit by hand. Rebuild with:")
    w("#   python tools/build_workshop_instances.py")
    w("# Source: workshops.csv (framework data). References the schema by namespace.")
    w("#")
    w("# Single source: the owned links (practices taught, the duty that runs it, and")
    w("# deliverables produced) are written once from the workshop side; inverses are")
    w("# free via owl:inverseOf. The activities a workshop involves and the skills it")
    w("# applies are NOT stored: they are derived by property chain from its")
    w("# deliverables and were proven at build time to equal the source columns before")
    w("# those columns were dropped. Links to milestones, stakeholders, workshop steps,")
    w("# and template sections are DEFERRED to those classes.")
    w("")
    w(f"@prefix spf:  <{ns}> .")
    w("@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .")
    w("@prefix owl:  <http://www.w3.org/2002/07/owl#> .")
    w("")
    w("#################################################################")
    w(f"#  Workshops ({len(rows)})")
    w("#################################################################")
    n_prose = n_urls = 0
    for r in rows:
        name = ws(r[NAMECOL])
        parts = ["a spf:Workshop", f'rdfs:label "{ttl_str(name)}"@en']
        for col, prop in PROSE:
            text = prose(r.get(col))
            if text:
                parts.append(f'{prop} "{ttl_str(text)}"@en')
                n_prose += 1
        for col, prop, cls in CONTROLLED:
            parts.append(f"{prop} spf:{choices[cls][ws(r.get(col))]}")
        for col, prop, kind, *_ in LINKS:
            items = sorted({f"spf:{localname(v, kind)}" for v in split_list(r.get(col))})
            if items:
                parts.append(f"{prop} {' , '.join(items)}")
        for col, prop in URLS:
            u = (r.get(col) or "").strip()
            if u:
                parts.append(f"{prop} <{u}>")
                n_urls += 1
        w(f"spf:workshop-{slug(name)} " + " ;\n    ".join(parts) + " .")
        w("")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(out) + "\n", encoding="utf-8")

    print("OK — wrote " + str(args.out) + f" (source read as {enc})")
    print(f"  workshops:               {len(rows)}")
    for col, prop, *_ in LINKS:
        print(f"  {prop}: {len(pairs[col])} links")
    print("  mirrors agree:           " + "; ".join(mirror_report))
    print("  derived, not stored (each proven == its source column):")
    for prop, n in derived_counts.items():
        print(f"      {prop}: {n}")
    print(f"  written fields:          {n_prose} non-empty")
    print(f"  links out:               {n_urls}")
    print(f"  allowed-empty cells:     {sum(len(v) for v in ALLOWED_EMPTY.values())}")


if __name__ == "__main__":
    main()
