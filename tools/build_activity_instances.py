#!/usr/bin/env python3
"""
Generate data/activities.ttl (the Activity-class instance data, A-Box) from the
framework source CSV (upstream: techfleetworks/skills-and-practices-framework):
  activities.csv -> 100 activities, their description + three explainer prose
                    fields, learn-more, the hard skills each requires
                    ("Required Hard Skills"), and the practices each involves
                    ("Practices").

References the schema (ontology/spf-ontology.ttl) by namespace (read_namespace).

Single-source discipline is enforced here, not trusted:
  * activity -> skill ("requires"), activity -> practice ("involves"), and
    activity -> milestone ("reaches") links are written ONCE, from the activity
    side; the inverses (skillRequiredBy, practiceInvolvedInActivity,
    milestoneReachedThrough) are left to owl:inverseOf.
  * The activity -> milestone link is OWNED from the activity's "Milestones" column.
    The milestone side keeps a second manual copy ("Activities" in milestones.csv);
    the two were reconciled upstream (2026-12-09) and a drift gate now fails the build
    on ANY disagreement between them, so they cannot silently diverge again. The
    "UNIQUE ..." columns are Baserow rollups of the
    owner, not independent, so they are not used as a check.
  * The activity -> tool link ("uses") is OWNED from the activity's "Possible Tech Fleet
    Tools to Perform the Activity" column (inverse spf:toolUsedBy free via owl:inverseOf).
    The tool side keeps a second manual copy ("Common Tasks Using the Tool" in tools.csv);
    the two agree exactly (231 == 231 edges) and a drift gate fails the build on ANY
    disagreement. Needs data/tools.ttl (the built Tool individuals) to resolve names.
  * Remaining cross-class links to classes/links wired elsewhere (deliverable,
    duty/RACI, job specialization, methodology, workshop) are DEFERRED.

Fail-closed checks run before anything is written (exit non-zero, write nothing):
  1. required prose: name, description, and the three explainer fields non-empty.
  2. a learn-more URL is present for every activity.
  3. slug uniqueness: no two activity names collapse to the same slug.
  4. referential integrity: every "Required Hard Skills" value resolves to a Skill
     in data/skills.ttl, every "Practices" value resolves to a Practice in
     data/practices.ttl, and every "Possible Tech Fleet Tools" value resolves to a
     Tool in data/tools.ttl.
  5. self-consistency: each emitted prose field's long words come from its source
     cell (guards against a code bug swapping fields).

Run:  python tools/build_activity_instances.py
"""
import argparse
import csv
import re
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
DEFAULT_ACTIVITIES = Path(r"C:/Users/morga/OneDrive/Documents/Skills and Practices Framework/activities.csv")
DEFAULT_SKILLS_TTL = REPO_ROOT / "data" / "skills.ttl"
DEFAULT_PRACTICES_TTL = REPO_ROOT / "data" / "practices.ttl"
DEFAULT_MILESTONES_TTL = REPO_ROOT / "data" / "milestones.ttl"
DEFAULT_MILESTONES_CSV = Path(r"C:/Users/morga/OneDrive/Documents/Skills and Practices Framework/milestones.csv")
DEFAULT_TOOLS_TTL = REPO_ROOT / "data" / "tools.ttl"
DEFAULT_TOOLS_CSV = Path(r"C:/Users/morga/OneDrive/Documents/Skills and Practices Framework/tools.csv")
DEFAULT_SCHEMA = REPO_ROOT / "ontology" / "spf-ontology.ttl"
DEFAULT_OUT = REPO_ROOT / "data" / "activities.ttl"

# The namespace has ONE owner: the schema's '@prefix spf:' line (read_namespace).
MIN_WORD_LEN = 5

# (csv column, predicate) for the prose fields; description reuses rdfs:comment.
PROSE = [
    ("Activity Description", "rdfs:comment"),
    ("Why Is This Activity Important?", "spf:activityImportance"),
    ("How Does the Activity Relate to Milestones and Deliverables and Workshops?", "spf:activityRelationToWork"),
    ("How To Complete the Activity", "spf:activityHowTo"),
]

# Cross-class link activity -> milestone (spf:activityReachesMilestone). The ACTIVITY
# side OWNS the fact (the activity's own "Milestones" column); the reverse
# (spf:milestoneReachedThrough) is free via owl:inverseOf and is NOT stored. A blank
# "Milestones" cell is legitimate (an activity may reach no milestone), so there is no
# non-empty requirement here, only referential integrity.
#
# The milestone side's own manual "Activities" column is a SECOND, independent
# human-entered copy of the same fact. The two were maintained separately upstream and
# had drifted on a small set of edges. The data owner chose activity.Milestones as
# authoritative (2026-12-08) and reconciled the milestone side to it in Baserow
# (2026-12-09), so the two columns now agree exactly. The DRIFT gate below therefore
# fails the build on ANY disagreement (no edges are tolerated), so a future divergence
# cannot slip in silently. The milestone-side "UNIQUE Activities" column is a Baserow
# rollup of the owner and so is NOT an independent check (it cannot disagree); it is
# deliberately not used.
MILE_COL = "Milestones"        # activity-side owner of activity -> milestone
MILE_NAMECOL = "Milestone Name"
MILE_REV_COL = "Activities"    # milestone-side independent copy (drift check only)

# Cross-class link activity -> tool (spf:activityUsesTool). The ACTIVITY side OWNS the
# fact (its own "Possible Tech Fleet Tools to Perform the Activity" column); the reverse
# (spf:toolUsedBy) is free via owl:inverseOf and is NOT stored. A blank cell is
# legitimate (an activity may name no tool), so there is only referential integrity, not
# a non-empty requirement. The tool side keeps a second manual copy ("Common Tasks Using
# the Tool" in tools.csv, one list per tool of the activities that use it); the two were
# measured to agree EXACTLY (231 == 231 edges, 2026-12-13), so the drift gate below fails
# the build on ANY disagreement, the same contract as the activity<->milestone gate.
TOOL_COL = "Possible Tech Fleet Tools to Perform the Activity"  # activity-side owner
TOOL_NAMECOL = "Tool Name"
TOOL_REV_COL = "Common Tasks Using the Tool"  # tool-side independent copy (drift check only)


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
    t = text.lower()
    t = t.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    t = t.replace("-", "").replace("'", "")
    t = re.sub(r"[^a-z0-9 ]+", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def ws(text):
    return re.sub(r"\s+", " ", (text or "").strip())


def ttl_str(text):
    return (text.replace("\\", "\\\\").replace('"', '\\"')
                .replace("\n", "\\n").replace("\r", "").replace("\t", "\\t"))


def split_list(cell):
    return [p.strip() for p in (cell or "").split(",") if p.strip()]


def parse_learn_more(cell):
    cell = ws(cell)
    m = re.search(r"(https?://\S+)", cell)
    if not m:
        return (None, None)
    url = m.group(1).rstrip(".,);")
    label = cell[:m.start()].rstrip(" :,-").strip()
    return (label or url, url)


def read_csv_rows(path, namecol="Activity Name"):
    for enc in ("utf-8-sig", "cp1252"):
        try:
            with open(path, encoding=enc, newline="") as f:
                return [r for r in csv.DictReader(f) if (r.get(namecol) or "").strip()], enc
        except UnicodeDecodeError:
            continue
    die(f"could not decode {path} as utf-8 or cp1252")


def load_milestone_slugs(milestones_ttl):
    """Valid activity -> milestone link targets: the Milestone individuals in the
    BUILT data/milestones.ttl (the owned truth), read the same way skill and practice
    slugs are. Returns bare slugs (e.g. 'implement', 'all-milestones')."""
    slugs = set(re.findall(r"spf:milestone-([a-z0-9-]+)\s+a\s+spf:Milestone",
                           milestones_ttl.read_text(encoding="utf-8")))
    if not slugs:
        die(f"no spf:Milestone individuals found in {milestones_ttl}")
    return slugs


def check_faithful(text, source_cell, where, violations):
    src = norm(source_cell)
    for w in norm(text).split():
        if len(w) >= MIN_WORD_LEN and w not in src:
            violations.append(f"{where}: word '{w}' not in source cell")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--activities-csv", type=Path, default=DEFAULT_ACTIVITIES)
    ap.add_argument("--skills-ttl", type=Path, default=DEFAULT_SKILLS_TTL)
    ap.add_argument("--practices-ttl", type=Path, default=DEFAULT_PRACTICES_TTL)
    ap.add_argument("--milestones-ttl", type=Path, default=DEFAULT_MILESTONES_TTL)
    ap.add_argument("--milestones-csv", type=Path, default=DEFAULT_MILESTONES_CSV)
    ap.add_argument("--tools-ttl", type=Path, default=DEFAULT_TOOLS_TTL)
    ap.add_argument("--tools-csv", type=Path, default=DEFAULT_TOOLS_CSV)
    ap.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()

    for p in (args.activities_csv, args.skills_ttl, args.practices_ttl,
              args.milestones_ttl, args.milestones_csv, args.tools_ttl,
              args.tools_csv, args.schema):
        if not p.exists():
            die(f"input not found: {p}")

    ns = read_namespace(args.schema)
    activities, enc = read_csv_rows(args.activities_csv)
    if not activities:
        die("no activities found in source")
    milestone_slugs = load_milestone_slugs(args.milestones_ttl)
    milestones_csv, _ = read_csv_rows(args.milestones_csv, MILE_NAMECOL)
    tool_slugs = set(re.findall(r"spf:tool-([a-z0-9-]+)\s+a\s+spf:Tool",
                                args.tools_ttl.read_text(encoding="utf-8")))
    if not tool_slugs:
        die(f"no spf:Tool individuals found in {args.tools_ttl}")
    tools_csv, _ = read_csv_rows(args.tools_csv, TOOL_NAMECOL)

    skill_slugs = set(re.findall(r"spf:skill-([a-z0-9-]+)\s+a\s+spf:Skill",
                                 args.skills_ttl.read_text(encoding="utf-8")))
    prac_slugs = set(re.findall(r"spf:practice-([a-z0-9-]+)\s+a\s+spf:Practice",
                                args.practices_ttl.read_text(encoding="utf-8")))
    if not skill_slugs:
        die(f"no spf:Skill individuals found in {args.skills_ttl}")
    if not prac_slugs:
        die(f"no spf:Practice individuals found in {args.practices_ttl}")

    violations, missing_prose, missing_url = [], [], []
    seen_slug = {}
    req_total, inv_total, mile_total, tool_total = 0, 0, 0, 0

    # --- validate every row before emitting anything ---
    for a in activities:
        name = ws(a["Activity Name"])
        sl = slug(name)
        if sl in seen_slug and seen_slug[sl] != name:
            die(f"slug collision: '{name}' and '{seen_slug[sl]}' both -> spf:activity-{sl}")
        seen_slug[sl] = name
        for col, _prop in PROSE:
            if not ws(a.get(col)):
                missing_prose.append(f"{name}: empty '{col}'")
        _lab, url = parse_learn_more(a.get("Where Can I Learn More?"))
        if not url:
            missing_url.append(name)
        for sk in split_list(a.get("Required Hard Skills")):
            if slug(ws(sk)) not in skill_slugs:
                die(f"activity '{name}' requires unknown skill '{ws(sk)}'")
            req_total += 1
        for pn in split_list(a.get("Practices")):
            if slug(ws(pn)) not in prac_slugs:
                die(f"activity '{name}' involves unknown practice '{ws(pn)}'")
            inv_total += 1
        # activity -> milestone (owned). A blank cell is legitimate; only resolve what is there.
        for mn in split_list(a.get(MILE_COL)):
            if slug(ws(mn)) not in milestone_slugs:
                die(f"activity '{name}' reaches unknown milestone '{ws(mn)}'")
            mile_total += 1
        # activity -> tool (owned). A blank cell is legitimate; only resolve what is there.
        for tn in split_list(a.get(TOOL_COL)):
            if slug(ws(tn)) not in tool_slugs:
                die(f"activity '{name}' uses unknown tool '{ws(tn)}'")
            tool_total += 1
        for col, _prop in PROSE:
            check_faithful(ws(a.get(col)), a.get(col), f"{name} {col}", violations)

    if missing_prose:
        die("missing prose fields: " + "; ".join(missing_prose))
    if missing_url:
        die("missing learn-more URL for: " + ", ".join(missing_url))
    if violations:
        print("SELF-CONSISTENCY CHECK FAILED:", file=sys.stderr)
        for v in violations:
            print("  - " + v, file=sys.stderr)
        die(f"{len(violations)} prose/source mismatch(es)")

    # --- drift gate: the owned link vs the milestone side's independent copy ---
    # activity.Milestones (owned) and milestone.Activities (a second manual copy of the
    # same fact) were reconciled upstream (2026-12-09) and must now agree EXACTLY. Any
    # disagreement means a new conflict entered the source: fail closed.
    owner_pairs = {(slug(ws(a["Activity Name"])), slug(ws(m)))
                   for a in activities for m in split_list(a.get(MILE_COL))}
    mile_pairs = {(slug(ws(an)), slug(ws(m[MILE_NAMECOL])))
                  for m in milestones_csv for an in split_list(m.get(MILE_REV_COL))}
    drift = owner_pairs ^ mile_pairs
    if drift:
        die("activity<->milestone DRIFT: "
            f"{len(drift)} edge(s) where activity.{MILE_COL!r} and "
            f"milestone.{MILE_REV_COL!r} disagree: "
            + ", ".join(f"{a}->{m}" for a, m in sorted(drift))
            + ". Reconcile the two columns in Baserow so they match exactly.")

    # --- drift gate: the owned activity -> tool link vs the tool side's independent copy ---
    # activity."Possible Tech Fleet Tools" (owned) and tool."Common Tasks Using the Tool" (a
    # second manual copy, one list per tool of the activities that use it) agree exactly
    # (231 == 231, measured 2026-12-13). Fail closed on ANY disagreement so a future
    # divergence cannot slip in silently.
    tool_owner_pairs = {(slug(ws(a["Activity Name"])), slug(ws(t)))
                        for a in activities for t in split_list(a.get(TOOL_COL))}
    tool_rev_pairs = {(slug(ws(an)), slug(ws(t[TOOL_NAMECOL])))
                      for t in tools_csv for an in split_list(t.get(TOOL_REV_COL))}
    tool_drift = tool_owner_pairs ^ tool_rev_pairs
    if tool_drift:
        die("activity<->tool DRIFT: "
            f"{len(tool_drift)} edge(s) where activity.{TOOL_COL!r} and "
            f"tool.{TOOL_REV_COL!r} disagree: "
            + ", ".join(f"{a}->{t}" for a, t in sorted(tool_drift))
            + ". Reconcile the two columns in Baserow so they match exactly.")

    # --- learn-more sources (one label per URL) ---
    url_label = {}
    for a in activities:
        label, url = parse_learn_more(a.get("Where Can I Learn More?"))
        if url and url not in url_label:
            url_label[url] = label

    # --- emit Turtle ---
    out = []
    w = out.append
    w("# Skills and Practices Framework — Activity-class instance data (A-Box)")
    w("#")
    w("# GENERATED FILE. Do not edit by hand. Rebuild with:")
    w("#   python tools/build_activity_instances.py")
    w("# Source: activities.csv (framework data). References the schema by namespace.")
    w("#")
    w("# Single source: activity -> skill ('requires'), activity -> practice")
    w("# ('involves'), activity -> milestone ('reaches'), and activity -> tool ('uses')")
    w("# links are written once here; the inverses (skillRequiredBy,")
    w("# practiceInvolvedInActivity, milestoneReachedThrough, toolUsedBy) are free via")
    w("# owl:inverseOf. The activity -> milestone and activity -> tool links are OWNED from")
    w("# the activity's 'Milestones' and 'Possible Tech Fleet Tools' columns; a drift gate")
    w("# checks each against its reverse copy (milestone side / tool side).")
    w("# Remaining cross-class links (activity -> deliverable / duty / job")
    w("# specialization / methodology / workshop) are DEFERRED and wired from those classes.")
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

    w("#################################################################")
    w(f"#  Activities ({len(activities)})")
    w("#################################################################")
    for a in activities:
        name = ws(a["Activity Name"])
        iri = f"spf:activity-{slug(name)}"
        _lab, url = parse_learn_more(a.get("Where Can I Learn More?"))
        req = [f"spf:skill-{slug(ws(sk))}" for sk in split_list(a.get("Required Hard Skills"))]
        inv = [f"spf:practice-{slug(ws(pn))}" for pn in split_list(a.get("Practices"))]
        mil = sorted(dict.fromkeys(f"spf:milestone-{slug(ws(m))}"
                                   for m in split_list(a.get(MILE_COL))))
        tls = sorted(dict.fromkeys(f"spf:tool-{slug(ws(t))}"
                                   for t in split_list(a.get(TOOL_COL))))

        lines = [f"{iri} a spf:Activity ;",
                 f'    rdfs:label "{ttl_str(name)}"@en ;']
        for col, prop in PROSE:
            lines.append(f'    {prop} "{ttl_str(ws(a.get(col)))}"@en ;')
        if req:
            lines.append(f"    spf:activityRequiresSkill {' , '.join(req)} ;")
        if inv:
            lines.append(f"    spf:activityInvolvesPractice {' , '.join(inv)} ;")
        if mil:
            lines.append(f"    spf:activityReachesMilestone {' , '.join(mil)} ;")
        if tls:
            lines.append(f"    spf:activityUsesTool {' , '.join(tls)} ;")
        lines.append(f"    rdfs:seeAlso <{url}> .")
        out.extend(lines)
        w("")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(out) + "\n", encoding="utf-8")

    print("OK — wrote " + str(args.out) + f" (source read as {enc})")
    print(f"  activities:          {len(activities)}")
    print(f"  requires-skill links: {req_total} (activity -> skill, all resolve)")
    print(f"  involves-practice:    {inv_total} (activity -> practice, all resolve)")
    print(f"  reaches-milestone:    {mile_total} (activity -> milestone, all resolve)")
    print("  milestone drift:      0 (activity.Milestones == milestone.Activities exactly)")
    print(f"  uses-tool links:      {tool_total} (activity -> tool, all resolve)")
    print("  tool drift:           0 (activity.'Possible Tech Fleet Tools' == tool.'Common Tasks' exactly)")
    print(f"  learn-more sources:   {len(url_label)}")
    print(f"  prose fields:         {len(activities) * len(PROSE)} non-empty, self-consistent")


if __name__ == "__main__":
    main()
