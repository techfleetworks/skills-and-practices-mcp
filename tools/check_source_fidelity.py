#!/usr/bin/env python3
"""
Build-time source-fidelity check (ADR-0004).

The companion to the CI keystone in tools/check_ontology.py. The keystone proves,
from repo files alone, that every stored link has one registered owner and that no
known-duplicate column is also an owner. THIS check needs the framework source CSVs,
so it runs where the generators run, not in CI: for every duplicate column declared in
ontology/source-of-truth.json, it reads the duplicate and the owner from the CSVs and
fails closed unless they satisfy the declared `check`.

Checks implemented:
  * owner-superset: the owner column must contain every (key, value) the duplicate
    column asserts, except the edges recorded in `allowlist`. A NEW drift edge (one not
    in the allowlist) fails the build. An allowlist edge that no longer drifts (it was
    reconciled upstream) is reported so the allowlist can shrink. The duplicate columns
    are also required to be identical across every source row (they are declared generic);
    a per-row difference fails.
  * owner-superset-reverse: the same drift gate for a duplicate that is a per-row REVERSE
    pointer rather than a generic column. Each row of the duplicate file is an object, and
    its `dup_pointer_column` names the owning subject (e.g. deliverables.csv's "Duty Who
    Owns the Deliverable" names the owning duty). Both the owner list column and the reverse
    pointer are normalized to (owner_key, object) edges; the owner must be a superset of the
    duplicate except the allowlisted drift. A pointer that names a non-existent owner is a
    referential failure. Owner-only edges (the owner holds more than the incomplete copy)
    are acceptable and only reported, since the owner is authoritative.
  * must-agree: reported as enforced by the owning generator's own mirror gate (that
    generator fails closed on disagreement at build time); not re-checked here.
  * documented: a known duplicate whose cross-check is not yet implemented; reported as
    an open gap. The keystone's disjointness rule still stops it from becoming an owner.

Run:  python tools/check_source_fidelity.py           (defaults to the framework folder)
      python tools/check_source_fidelity.py --src-dir <folder>
Exits non-zero on any undeclared drift, a missing file or column, or a non-generic
duplicate column.
"""
import argparse
import csv
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_REGISTRY = REPO_ROOT / "ontology" / "source-of-truth.json"
DEFAULT_SRC_DIR = Path(r"C:/Users/morga/OneDrive/Documents/Skills and Practices Framework")


def die(msg):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(1)


def read_rows(path):
    if not path.exists():
        die(f"source file not found: {path}")
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        return [r for r in reader], (reader.fieldnames or [])


def items(cell):
    return {p.strip() for p in (cell or "").split(",") if p.strip()}


def check_owner_superset(src_dir, fact, dup, problems, notes):
    owner = fact["owner"]
    key_col = dup.get("owner_key_column")
    if not key_col:
        die(f"{fact['id']}: owner-superset duplicate needs 'owner_key_column'")
    owner_rows, owner_cols = read_rows(src_dir / owner["file"])
    for c in (key_col, owner["column"]):
        if c not in owner_cols:
            die(f"{owner['file']} is missing column '{c}'")
    owner_by_key = {}
    for r in owner_rows:
        k = (r.get(key_col) or "").strip()
        if k:
            owner_by_key[k] = items(r.get(owner["column"]))

    dup_rows, dup_cols = read_rows(src_dir / dup["file"])
    role_map = dup.get("role_map", {})
    allow = {}
    for e in dup.get("allowlist", []):
        allow.setdefault(e["role"], set()).add(e["activity"])

    for col, role in role_map.items():
        if col not in dup_cols:
            die(f"{dup['file']} is missing duplicate column '{col}'")
        values = [(r.get(col) or "").strip() for r in dup_rows]
        distinct = set(values)
        if len(distinct) > 1:
            problems.append(f"{fact['id']}: duplicate column '{col}' is declared generic "
                            f"(identical across rows) but has {len(distinct)} distinct values")
            continue
        dup_set = items(values[0]) if values else set()
        if role not in owner_by_key:
            problems.append(f"{fact['id']}: role '{role}' (from '{col}') is not a value of "
                            f"'{owner['file']}:{key_col}'")
            continue
        owner_set = owner_by_key[role]
        drift = dup_set - owner_set
        allowed = allow.get(role, set())
        undeclared = drift - allowed
        if undeclared:
            for a in sorted(undeclared):
                problems.append(f"{fact['id']}: NEW drift — '{role}' lists '{a}' in "
                                f"'{dup['file']}', but the owner '{owner['file']}:"
                                f"{owner['column']}' does not, and it is not in the allowlist")
        reconciled = allowed - drift
        for a in sorted(reconciled):
            notes.append(f"{fact['id']}: allowlist edge reconciled upstream — '{role}' / "
                         f"'{a}' now agrees; remove it from the allowlist")


def check_owner_superset_reverse(src_dir, fact, dup, problems, notes):
    """Reverse per-row duplicate: each row of dup['file'] is an object, and
    dup['dup_pointer_column'] names its owning subject. Normalize both the owner
    list column and this reverse pointer to (owner_key, object) edges and require
    the owner to be a superset of the duplicate, except the allowlisted drift."""
    owner = fact["owner"]
    key_col = dup.get("owner_key_column")
    subj_col = dup.get("dup_subject_column")
    ptr_col = dup.get("dup_pointer_column")
    if not (key_col and subj_col and ptr_col):
        die(f"{fact['id']}: owner-superset-reverse needs 'owner_key_column', "
            f"'dup_subject_column', and 'dup_pointer_column'")

    owner_rows, owner_cols = read_rows(src_dir / owner["file"])
    for c in (key_col, owner["column"]):
        if c not in owner_cols:
            die(f"{owner['file']} is missing column '{c}'")
    owner_keys, owner_edges = set(), set()
    for r in owner_rows:
        k = (r.get(key_col) or "").strip()
        if not k:
            continue
        owner_keys.add(k)
        for obj in items(r.get(owner["column"])):
            owner_edges.add((k, obj))

    dup_rows, dup_cols = read_rows(src_dir / dup["file"])
    for c in (subj_col, ptr_col):
        if c not in dup_cols:
            die(f"{dup['file']} is missing duplicate column '{c}'")
    dup_edges = set()
    for r in dup_rows:
        subj = (r.get(subj_col) or "").strip()
        if not subj:
            continue
        for k in items(r.get(ptr_col)):
            if k not in owner_keys:
                problems.append(f"{fact['id']}: '{dup['file']}' row '{subj}' names owner "
                                f"'{k}' in '{ptr_col}', which is not a value of "
                                f"'{owner['file']}:{key_col}'")
                continue
            dup_edges.add((k, subj))

    allow = {(e["owner_key"], e["dup_subject"]) for e in dup.get("allowlist", [])}
    drift = dup_edges - owner_edges
    for k, o in sorted(drift - allow):
        problems.append(f"{fact['id']}: NEW drift — '{dup['file']}' says owner '{k}' owns "
                        f"'{o}', but the owner '{owner['file']}:{owner['column']}' does not "
                        f"list it, and it is not in the allowlist")
    for k, o in sorted(allow - drift):
        notes.append(f"{fact['id']}: allowlist edge reconciled upstream — '{k}' / '{o}' "
                     f"now agrees with the owner; remove it from the allowlist")
    owner_only = owner_edges - dup_edges
    if owner_only:
        notes.append(f"{fact['id']}: {len(owner_only)} owned edge(s) absent from the "
                     f"duplicate '{dup['file']}:{ptr_col}' (acceptable; the owner is "
                     f"authoritative and may hold more than the copy)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY)
    ap.add_argument("--src-dir", type=Path, default=DEFAULT_SRC_DIR)
    args = ap.parse_args()

    if not args.registry.exists():
        die(f"registry not found: {args.registry}")
    registry = json.loads(args.registry.read_text(encoding="utf-8"))
    facts = registry.get("facts") or die("registry declares no facts")

    problems, notes = [], []
    checked = {"owner-superset": 0, "owner-superset-reverse": 0, "must-agree": 0, "documented": 0}
    for fact in facts:
        for dup in fact.get("duplicates", []):
            kind = dup.get("check")
            if kind == "owner-superset":
                check_owner_superset(args.src_dir, fact, dup, problems, notes)
                checked["owner-superset"] += 1
            elif kind == "owner-superset-reverse":
                check_owner_superset_reverse(args.src_dir, fact, dup, problems, notes)
                checked["owner-superset-reverse"] += 1
            elif kind == "must-agree":
                checked["must-agree"] += 1  # enforced by the owning generator's mirror gate
            elif kind == "documented":
                checked["documented"] += 1
                notes.append(f"{fact['id']}: duplicate in '{dup['file']}' is declared but its "
                             f"cross-check is not yet implemented (open gap): {dup.get('note', '')}")
            else:
                die(f"{fact['id']}: unknown duplicate check '{kind}'")

    for n in notes:
        print("NOTE: " + n)
    if problems:
        print(f"FAIL: {len(problems)} source-fidelity problem(s)", file=sys.stderr)
        for m in problems:
            print("  - " + m, file=sys.stderr)
        sys.exit(1)
    print("OK: source fidelity passed")
    print(f"  owner-superset checks:  {checked['owner-superset']} (generic column, drift within allowlist)")
    print(f"  owner-superset-reverse: {checked['owner-superset-reverse']} (reverse per-row pointer, drift within allowlist)")
    print(f"  must-agree duplicates:  {checked['must-agree']} (enforced by each owning generator)")
    print(f"  documented duplicates:  {checked['documented']} (declared; cross-check pending)")


if __name__ == "__main__":
    main()
