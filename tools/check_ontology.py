#!/usr/bin/env python3
"""
The repository's architecture gate. It reads the schema and every data file and
fails (exit 1) if the built ontology breaks a single-source rule. It needs only
the files in this repo, not the framework source CSVs, so it runs in CI.

Every rule is read from the schema itself, so a new class is covered as soon as
its properties are declared:

  1. derive, don't store: a property the schema derives with
     owl:propertyChainAxiom has no stored triple in any data file, and neither
     does its owl:inverseOf partner (the same rollup written backwards) or any
     property it is a sub-property of (the same rollup written on the parent).
  2. inverse once: for every owl:inverseOf pair, at most one direction is stored.
  3. declared vocabulary: every spf: predicate and every spf: class used in the
     data is declared in the schema, and so is every link of every property
     chain. Every spf: individual the schema itself points at (for example with
     rdfs:seeAlso) is declared in the schema or typed in the data.
  4. well-formed links: every spf: individual a data file points at is typed
     (rdf:type) in some data file or in the schema; only a property declared an
     owl:DatatypeProperty holds a literal; and where the schema gives a property,
     or a property it is a sub-property of, an spf: rdfs:domain or rdfs:range,
     the subject or the individual it points at has that class.
  5. no vacuous chain: every property chain derives at least one result from the
     data. A chain that derives nothing means a data file is missing or emptied,
     or the schema and the data have drifted onto different names.
  6. functional once: a property the schema declares owl:FunctionalProperty has
     at most one object per subject in the data.

It fails closed: no data files, an unparsable file, data that uses no spf:
predicate at all, or a schema with no property chains or no inverses is an
error, never a pass. On success it prints what it inspected.

Run:  python tools/check_ontology.py
"""
import argparse
import json
import sys
from pathlib import Path

from rdflib import Graph, Literal, OWL, RDF, RDFS, URIRef

REPO_ROOT = Path(__file__).resolve().parent.parent


def die(msg):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(1)


def parse(path):
    g = Graph()
    try:
        # Parse from text: on Windows a 'C:\\...' path string can be read as a URL.
        g.parse(data=path.read_text(encoding="utf-8"), format="turtle")
    except Exception as e:  # report: an unreadable file must fail the gate
        die(f"could not parse {path}: {e}")
    return g


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--schema", type=Path, default=REPO_ROOT / "ontology" / "spf-ontology.ttl")
    ap.add_argument("--data-dir", type=Path, default=REPO_ROOT / "data")
    ap.add_argument("--registry", type=Path,
                    default=REPO_ROOT / "ontology" / "source-of-truth.json")
    args = ap.parse_args()

    if not args.schema.exists():
        die(f"schema not found: {args.schema}")
    schema = parse(args.schema)
    ns = next((str(u) for p, u in schema.namespaces() if p == "spf"), None)
    if not ns:
        die(f"no '@prefix spf:' declaration in {args.schema}")

    files = sorted(args.data_dir.glob("*.ttl")) if args.data_dir.is_dir() else []
    if not files:
        die(f"no data files (*.ttl) found in {args.data_dir}")
    data = Graph()
    for f in files:
        data += parse(f)
    if not len(data):
        die("the data files hold no triples")

    def in_ns(x):
        return isinstance(x, URIRef) and str(x).startswith(ns)

    def loc(x):
        return str(x)[len(ns):] if str(x).startswith(ns) else str(x)

    def count(p):
        return sum(1 for _ in data.triples((None, p, None)))

    used = {p for p in data.predicates() if in_ns(p)}
    if not used:
        die(f"the data uses no predicate in the schema's namespace <{ns}> "
            f"(are the schema and the data on different namespaces?)")

    problems = []

    # --- 1. derive, don't store ---------------------------------------------
    chains = {}  # derived property -> list of link tuples
    for prop, lst in schema.subject_objects(OWL.propertyChainAxiom):
        chains.setdefault(prop, []).append(tuple(schema.items(lst)))
    if not chains:
        die("the schema declares no owl:propertyChainAxiom (nothing to check; "
            "was the schema truncated?)")
    inverse_pairs = sorted(schema.subject_objects(OWL.inverseOf))
    if not inverse_pairs:
        die("the schema declares no owl:inverseOf (was the schema truncated?)")
    partners = {}
    for p, q in inverse_pairs:
        partners.setdefault(p, set()).add(q)
        partners.setdefault(q, set()).add(p)
    for prop in sorted(chains):
        if count(prop):
            problems.append(f"derived property spf:{loc(prop)} has {count(prop)} stored triple(s); "
                            f"it is derived by property chain and must not be stored")
        for inv in sorted(partners.get(prop, ())):
            if count(inv):
                problems.append(f"spf:{loc(inv)} has {count(inv)} stored triple(s); it is the inverse "
                                f"of derived property spf:{loc(prop)} and must not be stored")
        for parent in sorted(set(schema.transitive_objects(prop, RDFS.subPropertyOf)) - {prop}):
            for q in sorted({parent} | partners.get(parent, set())):
                if count(q):
                    problems.append(f"spf:{loc(q)} has {count(q)} stored triple(s); derived property "
                                    f"spf:{loc(prop)} is a sub-property of spf:{loc(parent)}, so "
                                    f"storing it there would store a rollup")

    # --- 2. inverse once -----------------------------------------------------
    for p, q in inverse_pairs:
        if p != q and count(p) and count(q):
            problems.append(f"both directions of an inverse pair are stored: "
                            f"spf:{loc(p)} and spf:{loc(q)}")

    # --- 3. declared vocabulary ----------------------------------------------
    declared = {s for s in schema.subjects() if isinstance(s, URIRef)}
    for p in sorted(used - declared):
        problems.append(f"data uses spf:{loc(p)}, which the schema does not declare")
    used_classes = {o for o in data.objects(None, RDF.type) if in_ns(o)}
    for c in sorted(used_classes - declared):
        problems.append(f"data types an individual as spf:{loc(c)}, a class the schema does not declare")
    for prop, links_list in sorted(chains.items()):
        for links in links_list:
            for link in links:
                if link not in declared:
                    problems.append(f"chain for spf:{loc(prop)} names spf:{loc(link)}, "
                                    f"which the schema does not declare")

    for o in sorted({o for o in schema.objects() if in_ns(o)} - declared
                    - set(data.subjects(RDF.type, None))):
        problems.append(f"the schema points at spf:{loc(o)}, which the schema does not "
                        f"declare and no data file types (is a data file missing?)")

    # --- 4. well-formed links ------------------------------------------------
    types = {}  # individual -> set of classes (data and schema)
    for g in (data, schema):
        for s, o in g.subject_objects(RDF.type):
            types.setdefault(s, set()).add(o)
    datatype_props = set(schema.subjects(RDF.type, OWL.DatatypeProperty))

    def inherited(p, constraint):
        """The spf: classes the schema gives p, or any property p is a
        sub-property of, as its rdfs:domain or rdfs:range."""
        return {c for q in schema.transitive_objects(p, RDFS.subPropertyOf)
                for c in schema.objects(q, constraint) if in_ns(c)}

    domains = {p: inherited(p, RDFS.domain) for p in used}
    ranges = {p: inherited(p, RDFS.range) for p in used}

    def has_class(ind, cls):
        return any(cls in set(schema.transitive_objects(t, RDFS.subClassOf))
                   for t in types.get(ind, ()))

    link_problems = set()
    for s, p, o in data:
        if p == RDF.type or not in_ns(p):
            continue
        for c in sorted(domains[p]):
            if not has_class(s, c):
                link_problems.add(f"spf:{loc(p)} is used on spf:{loc(s)}, which is not a "
                                  f"spf:{loc(c)} (the property's declared domain)")
        if isinstance(o, Literal):
            if p not in datatype_props:
                link_problems.add(f"spf:{loc(p)} holds a literal, but the schema does not "
                                  f"declare it an owl:DatatypeProperty")
        elif in_ns(o):
            if o not in types:
                link_problems.add(f"spf:{loc(p)} points at spf:{loc(o)}, which neither "
                                  f"the data nor the schema types")
            for c in sorted(ranges[p]):
                if o in types and not has_class(o, c):
                    link_problems.add(f"spf:{loc(p)} points at spf:{loc(o)}, which is not a "
                                      f"spf:{loc(c)} (the property's declared range)")
    link_problems = sorted(link_problems)
    problems += link_problems[:20]
    if len(link_problems) > 20:
        problems.append(f"... and {len(link_problems) - 20} more malformed link(s)")

    # --- 5. no vacuous chain -------------------------------------------------
    derived_total = 0
    for prop, links_list in sorted(chains.items()):
        for links in links_list:
            frontier = set(data.subject_objects(links[0]))
            for link in links[1:]:
                frontier = {(s, o2) for s, o in frontier for o2 in data.objects(o, link)}
            if not frontier:
                problems.append(f"chain derives nothing from the data (missing or emptied data "
                                f"file, or mismatched names?): spf:{loc(prop)} <= "
                                + " o ".join(loc(x) for x in links))
            derived_total += len(frontier)

    # --- 6. functional properties: at most one object per subject -----------
    functional = {fp for fp in schema.subjects(RDF.type, OWL.FunctionalProperty) if in_ns(fp)}
    for fp in sorted(functional):
        for subj in sorted(set(data.subjects(fp, None))):
            objs = set(data.objects(subj, fp))
            if len(objs) > 1:
                problems.append(f"spf:{loc(fp)} is declared functional but spf:{loc(subj)} has "
                                f"{len(objs)} values ({', '.join(sorted(loc(o) for o in objs))})")

    # --- 7. source-of-truth registry: one owner per fact, every stored link known --
    # The structural anti-drift keystone (ADR-0004). It needs only repo files, so it
    # runs in CI. It does NOT read the framework CSVs; the owner-vs-duplicate column
    # cross-check that needs them lives in tools/check_source_fidelity.py.
    #   a. every STORED entity-link predicate in the data is registered;
    #   b. each predicate is registered exactly once;
    #   c. every registered predicate is declared in the schema;
    #   d. owner columns and declared-duplicate columns are disjoint, so a column known
    #      to be a duplicate of one fact can never be registered as another's owner.
    if not args.registry.exists():
        die(f"source-of-truth registry not found: {args.registry}")
    try:
        registry = json.loads(args.registry.read_text(encoding="utf-8"))
    except Exception as e:
        die(f"could not parse registry {args.registry}: {e}")
    facts = registry.get("facts")
    if not facts:
        die(f"registry {args.registry} declares no facts")

    # STORED entity-link predicates: an object property asserted in the data between two
    # spf: individuals, that the schema does not derive (chain, inverse-of-derived, or a
    # rollup on a parent) and that is not a datatype property.
    derived = set(chains)
    for pr in chains:
        derived |= partners.get(pr, set())
        for parent in set(schema.transitive_objects(pr, RDFS.subPropertyOf)) - {pr}:
            derived |= {parent} | partners.get(parent, set())
    stored_links = set()
    for s, p, o in data:
        if p == RDF.type or not in_ns(p) or p in datatype_props or p in derived:
            continue
        if isinstance(o, Literal) or not in_ns(o):
            continue
        stored_links.add(loc(p))

    reg_preds = [f.get("predicate") for f in facts]
    seen_pred = set()
    for rp in reg_preds:
        if rp in seen_pred:
            problems.append(f"registry declares spf:{rp} more than once (a fact has one owner)")
        seen_pred.add(rp)
    for rp in sorted(seen_pred):
        if URIRef(ns + rp) not in declared:
            problems.append(f"registry declares spf:{rp}, which the schema does not declare")
    for lp in sorted(stored_links - seen_pred):
        problems.append(f"data stores spf:{lp}, which the source-of-truth registry does not "
                        f"register (declare its single owner in {args.registry.name})")
    for rp in sorted(seen_pred - stored_links):
        problems.append(f"registry registers spf:{rp}, but no data file stores it "
                        f"(a stale or wrong registry entry)")
    owner_cols, dup_cols = {}, {}
    for f in facts:
        own = f.get("owner")
        if own:
            owner_cols.setdefault((own["file"], own["column"]), []).append(f.get("predicate"))
        for d in f.get("duplicates", []):
            for c in d.get("columns", []):
                dup_cols.setdefault((d["file"], c), []).append(f.get("predicate"))
    for (fl, col), preds in sorted(owner_cols.items()):
        if len(preds) > 1:
            problems.append(f"column '{fl}:{col}' is the owner of more than one fact "
                            f"({', '.join('spf:' + p for p in preds)}); a column owns one fact")
    for key in sorted(set(owner_cols) & set(dup_cols)):
        fl, col = key
        problems.append(f"column '{fl}:{col}' is both an owner and a declared duplicate "
                        f"(a known duplicate can never be registered as an owner)")

    if problems:
        print(f"FAIL: {len(problems)} problem(s)", file=sys.stderr)
        for m in problems:
            print("  - " + m, file=sys.stderr)
        sys.exit(1)

    n_chains = sum(len(v) for v in chains.values())
    print("OK: architecture gate passed")
    print(f"  data files:             {len(files)} ({len(data)} triples)")
    print(f"  derived properties:     {len(chains)} ({n_chains} chains), 0 stored triples "
          f"(inverses included)")
    print(f"  chains:                 {n_chains}, derive {derived_total} links, each >= 1")
    print(f"  inverse pairs:          {len(inverse_pairs)}, none stored in both directions")
    print(f"  spf predicates in data: {len(used)}, all declared")
    print(f"  spf classes in data:    {len(used_classes)}, all declared")
    print(f"  typed individuals:      {len(types)}, links well-formed "
          f"({sum(1 for p in used if domains[p])} predicates domain-checked, "
          f"{sum(1 for p in used if ranges[p])} range-checked)")
    print(f"  functional properties:  {len(functional)}, each <= 1 value per subject")
    print(f"  source-of-truth:        {len(facts)} facts, {len(stored_links)} stored links all "
          f"registered, owners and duplicates disjoint")


if __name__ == "__main__":
    main()
