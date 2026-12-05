#!/usr/bin/env python3
"""
Generate data/practices.ttl (the Practice-class instance data, A-Box) from:
  - the framework source CSVs (upstream: techfleetworks/skills-and-practices-framework)
      practices_components.csv  -> 44 components, their descriptions, learn-more, source prose
      practices.csv             -> 7 practices, their descriptions, learn-more, component membership
  - tools/practice-atoms.json   -> the curated atomization (belief/behavior/self-check text)

The generated file references the schema (ontology/spf-ontology.ttl) by namespace.
Single-source discipline is enforced here, not trusted:
  * The practice -> component links are written ONCE, from the practice side only.
    The inverse (a component is part of its practices) is left to owl:inverseOf.
  * A practice's mindset and habits are NOT written. A reasoner derives them from the
    component links via the property chains in the schema.
  * Learn-more labels are written ONCE per URL; everything points at the URL.
Two fail-closed checks run before anything is written:
  1. faithfulness: every long word in an atom appears in its source cell (no fabrication).
  2. membership agreement: the practice "Practice Components" column and the component
     "Associated Practices" column describe the same set of pairs.

Run:
  python tools/build_practice_instances.py
Exits non-zero (writing nothing) if either check fails or an input is missing.
"""
import argparse
import csv
import json
import re
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
DEFAULT_COMPONENTS = Path(r"C:/Users/morga/OneDrive/Documents/Skills and Practices Framework/practices_components.csv")
DEFAULT_PRACTICES = Path(r"C:/Users/morga/OneDrive/Documents/Skills and Practices Framework/practices.csv")
DEFAULT_ATOMS = SCRIPT_DIR / "practice-atoms.json"
DEFAULT_OUT = REPO_ROOT / "data" / "practices.ttl"
DEFAULT_OUT_DISTINCTION = REPO_ROOT / "data" / "practice-skill-distinction.ttl"
DEFAULT_SCHEMA = REPO_ROOT / "ontology" / "spf-ontology.ttl"

# The namespace has ONE owner: the schema's '@prefix spf:' line (read_namespace).
# It is never hardcoded here, so a rename touches only the schema.
MIN_WORD_LEN = 5  # only words this long are checked for fabrication (short function words are allowed to be added)

ATOM_KINDS = [
    # (json key, class, composition predicate, iri prefix, source CSV column)
    ("belief", "spf:Belief", "spf:componentComprisesBelief", "belief", "Associated Mindsets of the Component"),
    ("behavior", "spf:Behavior", "spf:componentComprisesBehavior", "behavior", "Associated Habits of the Component"),
    ("selfcheck", "spf:SelfCheck", "spf:componentComprisesSelfCheck", "selfcheck", "Assessment Question"),
]


def die(msg):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(1)


def read_namespace(schema_path):
    """Single owner of the namespace: the schema's '@prefix spf:' line. Derive it, never hardcode."""
    m = re.search(r"@prefix\s+spf:\s+<([^>]+)>", schema_path.read_text(encoding="utf-8"))
    if not m:
        die(f"no '@prefix spf:' line found in schema {schema_path}")
    return m.group(1)


def slug(name):
    s = name.strip().lower()
    s = s.replace("&", " and ")
    s = re.sub(r"[^a-z0-9]+", "-", s)
    return s.strip("-")


def norm(text):
    """Lowercase, strip typographic marks and punctuation, drop hyphens/apostrophes, collapse spaces."""
    t = text.lower()
    t = t.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    t = t.replace("-", "").replace("'", "")
    t = re.sub(r"[^a-z0-9 ]+", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def ws(text):
    """Collapse all whitespace (incl. newlines) to single spaces; strip."""
    return re.sub(r"\s+", " ", (text or "").strip())


def ttl_str(text):
    """Escape a plain-literal Turtle string."""
    return (text.replace("\\", "\\\\").replace('"', '\\"')
                .replace("\n", "\\n").replace("\r", "").replace("\t", "\\t"))


def split_list(cell):
    return [p.strip() for p in (cell or "").split(",") if p.strip()]


def parse_learn_more(cell):
    """('label', 'url') or (None, None). Cell looks like 'Label, blah: https://...'."""
    cell = ws(cell)
    m = re.search(r"(https?://\S+)", cell)
    if not m:
        return (None, None)
    url = m.group(1).rstrip(".,);")
    label = cell[:m.start()].rstrip(" :,-").strip()
    return (label or url, url)


def check_faithful(atom, source_cell, where, violations):
    src = norm(source_cell)
    for w in norm(atom).split():
        if len(w) >= MIN_WORD_LEN and w not in src:
            violations.append(f"{where}: word '{w}' not found in source cell\n    atom:   {atom}\n    source: {ws(source_cell)}")


# (section key, class, iri prefix) for the practice-vs-skill distinction
DISTINCTION_SECTIONS = [
    ("practice", "spf:PracticeTrait", "practice-trait"),
    ("skill", "spf:SkillTrait", "skill-trait"),
    ("shared", "spf:SharedTrait", "shared-trait"),
]


def parse_difference(cell):
    """Parse the 'Difference between Practices and Skills' cell into {section: [points]}."""
    section = None
    out = {"practice": [], "skill": [], "shared": []}
    for raw in cell.splitlines():
        line = raw.strip()
        if not line:
            continue
        if re.match(r"^\s*1\.", line):
            if section is None:
                die(f"distinction point before any section header: {line!r}")
            out[section].append(re.sub(r"^\s*1\.\s*", "", line).strip())
            continue
        low = line.lower().rstrip(":").strip()
        if low.startswith("practices"):
            section = "practice"
        elif low.startswith("skills"):
            section = "skill"
        elif low.startswith("what they both have in common"):
            section = "shared"
        else:
            die(f"unrecognized line in distinction cell: {line!r}")
    return out


def build_distinction(practices, out_path, ns):
    col = "Difference between Practices and Skills"
    cells = [(ws(p.get("Practice Name")), p.get(col, "")) for p in practices]
    # all rows must carry the SAME text -> this is one shared resource, not per-practice
    variants = {re.sub(r"\s+", " ", (c or "").strip()) for _n, c in cells}
    if len(variants) != 1:
        die(f"'{col}' is not identical across the {len(cells)} practices ({len(variants)} variants); resolve in source first")
    canonical = cells[0][1]
    raw_numbered = len(re.findall(r"(?m)^\s*1\.", canonical))
    sections = parse_difference(canonical)
    parsed = sum(len(v) for v in sections.values())
    if parsed != raw_numbered:
        die(f"distinction parse mismatch: {raw_numbered} numbered lines but {parsed} parsed")
    for key, _cls, _pre in DISTINCTION_SECTIONS:
        if not sections[key]:
            die(f"distinction section '{key}' is empty")
    # faithfulness: each point is verbatim from the source cell (no reworded content)
    src_norm = norm(canonical)
    for key, _cls, _pre in DISTINCTION_SECTIONS:
        for t in sections[key]:
            if norm(t) not in src_norm:
                die(f"distinction point not found verbatim in source: {t!r}")

    out, counts, point_lines, iris = [], {}, [], []
    w = out.append
    for key, cls, pre in DISTINCTION_SECTIONS:
        counts[key] = 0
        for i, text in enumerate(sections[key], 1):
            iri = f"spf:{pre}-{i}"
            iris.append(iri)
            t = ws(text)
            if t and t[-1] not in ".!?":
                t += "."
            point_lines.append(f'{iri} a {cls} ; spf:statementText "{ttl_str(t)}"@en .')
            counts[key] += 1

    w("# Skills and Practices Framework — Practice vs Skill distinction (A-Box)")
    w("#")
    w("# GENERATED FILE. Do not edit by hand. Rebuild with:")
    w("#   python tools/build_practice_instances.py")
    w("# Source: the 'Difference between Practices and Skills' column of practices.csv,")
    w("# identical across all 7 practice rows (checked). One shared resource; the Practice")
    w("# and Skill classes point to it with rdfs:seeAlso in the schema, never copied per practice.")
    w("")
    w(f"@prefix spf:  <{ns}> .")
    w("@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .")
    w("")
    w("spf:practice-skill-distinction a spf:Distinction ;")
    w('    rdfs:label "Practice vs Skill distinction"@en ;')
    w('    rdfs:comment "How a team practice differs from a skill, and where the two are alike. Each point is a practice trait, a skill trait, or a shared trait."@en ;')
    w("    spf:distinctionComprisesPoint\n        " + " ,\n        ".join(iris) + " .")
    w("")
    out.extend(point_lines)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(out) + "\n", encoding="utf-8")
    return counts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--components-csv", type=Path, default=DEFAULT_COMPONENTS)
    ap.add_argument("--practices-csv", type=Path, default=DEFAULT_PRACTICES)
    ap.add_argument("--atoms", type=Path, default=DEFAULT_ATOMS)
    ap.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--out-distinction", type=Path, default=DEFAULT_OUT_DISTINCTION)
    args = ap.parse_args()

    for p in (args.components_csv, args.practices_csv, args.atoms, args.schema):
        if not p.exists():
            die(f"input not found: {p}")

    ns = read_namespace(args.schema)

    with open(args.components_csv, encoding="utf-8-sig", newline="") as f:
        components = [r for r in csv.DictReader(f) if (r.get("Component Name") or "").strip()]
    with open(args.practices_csv, encoding="utf-8-sig", newline="") as f:
        practices = [r for r in csv.DictReader(f) if (r.get("Practice Name") or "").strip()]
    atoms = json.loads(args.atoms.read_text(encoding="utf-8")).get("components", {})

    comp_names = [ws(c["Component Name"]) for c in components]
    comp_set = set(comp_names)
    prac_names = {ws(p["Practice Name"]) for p in practices}

    # --- check: atoms JSON and CSV cover exactly the same components ---
    missing_atoms = [n for n in comp_names if n not in atoms]
    extra_atoms = [n for n in atoms if n not in comp_set]
    if missing_atoms:
        die(f"components in CSV with no atoms entry: {missing_atoms}")
    if extra_atoms:
        die(f"atoms entries with no matching component: {extra_atoms}")

    # --- check 1: faithfulness of every atom to its source cell ---
    comp_by_name = {ws(c["Component Name"]): c for c in components}
    violations = []
    for name in comp_names:
        row = comp_by_name[name]
        for key, _cls, _pred, _pre, src_col in ATOM_KINDS:
            source_cell = row.get(src_col, "")
            for i, atom in enumerate(atoms[name].get(key, []), 1):
                check_faithful(atom, source_cell, f"{name} {key} #{i}", violations)
    if violations:
        print("FAITHFULNESS CHECK FAILED (an atom uses a word not in its source cell):", file=sys.stderr)
        for v in violations:
            print("  - " + v, file=sys.stderr)
        die(f"{len(violations)} faithfulness violation(s)")

    # --- check 2: membership agreement between the two CSV columns ---
    pairs_from_practice = set()  # (practice, component) from practices.csv "Practice Components"
    for p in practices:
        pn = ws(p["Practice Name"])
        for cn in split_list(p.get("Practice Components")):
            pairs_from_practice.add((pn, ws(cn)))
    pairs_from_component = set()  # (practice, component) from components.csv "Associated Practices"
    for c in components:
        cn = ws(c["Component Name"])
        for pn in split_list(c.get("Associated Practices")):
            pairs_from_component.add((ws(pn), cn))

    only_practice = pairs_from_practice - pairs_from_component
    only_component = pairs_from_component - pairs_from_practice
    if only_practice or only_component:
        print("MEMBERSHIP DISAGREEMENT between the two source columns:", file=sys.stderr)
        for pr, cn in sorted(only_practice):
            print(f"  - practice '{pr}' lists component '{cn}', but that component does not list the practice", file=sys.stderr)
        for pr, cn in sorted(only_component):
            print(f"  - component '{cn}' lists practice '{pr}', but that practice does not list the component", file=sys.stderr)
        die("membership columns do not agree; resolve in the source data first")

    # referential integrity: every component a practice lists must exist
    for pr, cn in sorted(pairs_from_practice):
        if cn not in comp_set:
            die(f"practice '{pr}' references unknown component '{cn}'")

    # --- collect learn-more sources (one label per URL) ---
    url_label = {}
    for row in components + practices:
        label, url = parse_learn_more(row.get("Where Can I Learn More?"))
        if url and url not in url_label:
            url_label[url] = label

    # --- emit Turtle ---
    out = []
    w = out.append
    w("# Skills and Practices Framework — Practice-class instance data (A-Box)")
    w("#")
    w("# GENERATED FILE. Do not edit by hand. Rebuild with:")
    w("#   python tools/build_practice_instances.py")
    w("# Source: the framework CSVs (practices.csv, practices_components.csv) plus the")
    w("# curated atom split in tools/practice-atoms.json. References the schema by namespace.")
    w("#")
    w("# Single source: practice -> component links are written once (the inverse is free")
    w("# via owl:inverseOf). A practice's mindset and habits are NOT stored here; a reasoner")
    w("# derives them from the component links through the schema's property chains.")
    w("# Cross-class links (practice -> skill / activity / duty / milestone / workshop) and")
    w("# the practice-to-practice 'requires' links are deferred to a later pass.")
    w("")
    w(f"@prefix spf:  <{ns}> .")
    w("@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .")
    w("@prefix owl:  <http://www.w3.org/2002/07/owl#> .")
    w("")

    if url_label:
        w("#################################################################")
        w("#  Learn-more sources — each labelled once; everything points here")
        w("#################################################################")
        for url in sorted(url_label):
            w(f'<{url}> rdfs:label "{ttl_str(url_label[url])}"@en .')
        w("")

    # practices
    w("#################################################################")
    w("#  Practices (7)")
    w("#################################################################")
    req_count = 0
    for p in practices:
        pn = ws(p["Practice Name"])
        piri = f"spf:practice-{slug(pn)}"
        comps = [f"spf:component-{slug(ws(cn))}" for cn in split_list(p.get("Practice Components"))]
        label, url = parse_learn_more(p.get("Where Can I Learn More?"))
        desc = ws(p.get("Practice Description"))
        # practice -> practice "requires" ("Other Practices Required")
        requires = [ws(r) for r in split_list(p.get("Other Practices Required"))]
        for rn in requires:
            if rn not in prac_names:
                die(f"practice '{pn}' requires unknown practice '{rn}'")
            if rn == pn:
                die(f"practice '{pn}' requires itself (not allowed; the property is irreflexive)")
        mirror = [ws(r) for r in split_list(p.get("From field: Other Practices Required", ""))]
        if mirror and set(mirror) != set(requires):
            die(f"practice '{pn}': 'Other Practices Required' and its mirror column disagree")
        req_iris = [f"spf:practice-{slug(r)}" for r in requires]
        req_count += len(req_iris)
        w(f"{piri} a spf:Practice ;")
        w(f'    rdfs:label "{ttl_str(pn)}"@en ;')
        if desc:
            w(f'    rdfs:comment "{ttl_str(desc)}"@en ;')
        if url:
            w(f"    rdfs:seeAlso <{url}> ;")
        if req_iris:
            w(f"    spf:practiceRequiresPractice {' , '.join(req_iris)} ;")
        joined = " ,\n        ".join(comps)
        w(f"    spf:practiceComprisesComponent\n        {joined} .")
        w("")

    # components + atoms
    w("#################################################################")
    w("#  Components (44), each with its atomic beliefs, behaviors, self-checks")
    w("#################################################################")
    counts = {"belief": 0, "behavior": 0, "selfcheck": 0}
    for c in components:
        cn = ws(c["Component Name"])
        cslug = slug(cn)
        ciri = f"spf:component-{cslug}"
        label, url = parse_learn_more(c.get("Where Can I Learn More?"))
        desc = ws(c.get("Component Description"))
        lines = [f"{ciri} a spf:Component ;", f'    rdfs:label "{ttl_str(cn)}"@en ;']
        if desc:
            lines.append(f'    rdfs:comment "{ttl_str(desc)}"@en ;')
        if url:
            lines.append(f"    rdfs:seeAlso <{url}> ;")
        atom_iris = {}
        for key, _cls, pred, pre, _src in ATOM_KINDS:
            items = atoms[cn].get(key, [])
            iris = [f"spf:{pre}-{cslug}-{i}" for i in range(1, len(items) + 1)]
            atom_iris[key] = list(zip(iris, items))
            counts[key] += len(items)
            if iris:
                lines.append(f"    {pred} {' , '.join(iris)} ;")
        # turn the last ';' into '.'
        lines[-1] = lines[-1][:-2] + " ."
        out.extend(lines)
        for key, _cls, _pred, _pre, _src in ATOM_KINDS:
            cls = dict((k[0], k[1]) for k in ATOM_KINDS)[key]
            for iri, text in atom_iris[key]:
                w(f'{iri} a {cls} ; spf:statementText "{ttl_str(ws(text))}"@en .')
        w("")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(out) + "\n", encoding="utf-8")

    # practice-vs-skill distinction (one shared resource, from the identical boilerplate column)
    dist_counts = build_distinction(practices, args.out_distinction, ns)

    total_atoms = sum(counts.values())
    print("OK — wrote " + str(args.out))
    print(f"  practices:          {len(practices)}")
    print(f"  components:         {len(components)}")
    print(f"  beliefs:            {counts['belief']}")
    print(f"  behaviors:          {counts['behavior']}")
    print(f"  self-checks:        {counts['selfcheck']}")
    print(f"  atoms total:        {total_atoms}")
    print(f"  learn-more sources: {len(url_label)}")
    print(f"  membership pairs:   {len(pairs_from_practice)} (both columns agree)")
    print(f"  requires links:     {req_count} (practice -> practice, no self-reference)")
    print(f"  faithfulness:       passed ({sum(1 for _ in comp_names)} components checked)")
    print("OK — wrote " + str(args.out_distinction))
    print(f"  practice-traits:    {dist_counts['practice']}")
    print(f"  skill-traits:       {dist_counts['skill']}")
    print(f"  shared-traits:      {dist_counts['shared']}")
    print(f"  distinction total:  {sum(dist_counts.values())} (source column identical across all 7 practices)")


if __name__ == "__main__":
    main()
