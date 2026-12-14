#!/usr/bin/env python3
"""
Proof that the repository's gates can fail. Each case runs the REAL script as a
subprocess against a small fixture with one planted violation and requires
exit 1, the right message, and (for the generators) no output file. A control
case with no violation must exit 0. A gate that passes a planted violation is
blind, and this script exits 1.

Covers:
  * tools/check_ontology.py          (the architecture gate)
  * tools/build_duty_instances.py    (fail-closed gates)
  * tools/build_jobfunction_instances.py (fail-closed gates, schema-bound chains)
  * tools/build_workshop_instances.py (fail-closed gates, mirrors, schema-bound chains)
  * tools/build_workshop_section_instances.py (fail-closed gates, mirrors, order proof)
  * tools/build_workshop_step_instances.py (fail-closed gates, mirrors, required/optional fields)
  * tools/build_methodology_instances.py (fail-closed gates, schema-bound written fields,
    owned methodology->activity tasks link resolved against the built activities, and
    methodology->jobfunction roles link via a curated map + known-unmapped allowlist)
  * tools/build_milestone_instances.py (fail-closed gates, learn-more parsing, ordering)
  * tools/build_projecttype_instances.py (fail-closed gates, blank-type export quirk)
  * tools/build_companytype_instances.py (label + owned deliverable/stakeholder
    context links, each mirror-gated against its second source copy)
  * tools/build_deliverable_instances.py (owned deliverable->milestone link, mirror gate)
  * tools/build_activity_instances.py (owned activity->milestone and activity->tool
    links, each with a reverse-copy drift gate; activity->tool is inverse-once)
  * tools/build_jobspecialization_instances.py (self-owned facts, optional comment,
    optional multi-valued tech job category)
  * tools/build_stakeholder_instances.py (self-owned facts + optional comment, no
    Data Type column -> description column is the file-identity guard; owned
    deliverable link reusing the serves family and owned workshop link, the latter
    mirror-gated against workshops."Who Takes Part")
  * tools/build_tool_instances.py (self-owned Tool class: required label/comment/
    category/features, optional competitors + homepage/docs seeAlso, fail-closed gates)

It needs only this repo (no framework source CSVs), so it runs in CI.

Run:  python tests/test_gates.py
"""
import csv
import importlib.util
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from rdflib import Graph, OWL, RDF

REPO = Path(__file__).resolve().parent.parent
SCHEMA = REPO / "ontology" / "spf-ontology.ttl"
SCHEMA_TEXT = SCHEMA.read_text(encoding="utf-8")
CHECK = REPO / "tools" / "check_ontology.py"
DUTY_GEN = REPO / "tools" / "build_duty_instances.py"
JF_GEN = REPO / "tools" / "build_jobfunction_instances.py"
WS_GEN = REPO / "tools" / "build_workshop_instances.py"

g = Graph()
g.parse(data=SCHEMA_TEXT, format="turtle")
NS = next(str(u) for p, u in g.namespaces() if p == "spf")
P = f"@prefix spf: <{NS}> .\n"
CORE_CHAIN = "owl:propertyChainAxiom ( spf:jobFunctionComprisesDuty spf:dutyCoreSkill )"

fails = []
ran = 0
FLOOR = 487  # the number of cases below; a run that executes fewer is not a pass


def check(cond, label, detail=""):
    global ran
    ran += 1
    print(("  ok  " if cond else "FAIL  ") + label + ("" if cond else f"\n        {detail[-400:]}"))
    if not cond:
        fails.append(label)


def run(cmd):
    p = subprocess.run([sys.executable, "-I", *map(str, cmd)], capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def must_fail(label, rc, msg, needle, wrote=False):
    check(rc == 1 and needle in msg and not wrote, f"{label} -> exit 1, names '{needle}'",
          f"rc={rc} wrote={wrote} output={msg}")


def write_csv(path, fields, rows):
    with open(path, "w", encoding="utf-8", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        wr.writeheader()
        wr.writerows(rows)


def slug_of(name):
    return "-".join(name.lower().split())


def swap(text, old, new):
    assert text.count(old) == 1, f"fixture drift: expected exactly one {old!r}"
    return text.replace(old, new)


# =====================================================================
#  1. tools/check_ontology.py, against a copy of the real repo data
# =====================================================================
print("check_ontology.py")


def gate(tmp, schema_text=SCHEMA_TEXT, plant=None, empty=False, mutate=None, registry_text=None):
    d = Path(tmp) / "data"
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir()
    if not empty:
        for f in (REPO / "data").glob("*.ttl"):
            shutil.copy(f, d / f.name)
    if plant is not None:
        (d / "zz-planted.ttl").write_text(P + plant, encoding="utf-8")
    if mutate:
        mutate(d)
    schema = Path(tmp) / "schema.ttl"
    schema.write_text(schema_text, encoding="utf-8")
    cmd = [CHECK, "--schema", schema, "--data-dir", d]
    if registry_text is not None:
        reg = Path(tmp) / "registry.json"
        reg.write_text(registry_text, encoding="utf-8")
        cmd += ["--registry", reg]
    return run(cmd)


def strip_predicate(file_name, predicate):
    def go(d):
        gg = Graph()
        gg.parse(data=(d / file_name).read_text(encoding="utf-8"), format="turtle")
        n = len(gg)
        gg.remove((None, gg.namespace_manager.expand_curie(predicate), None))
        assert len(gg) < n, f"fixture drift: no {predicate} in {file_name}"
        (d / file_name).write_text(gg.serialize(format="turtle"), encoding="utf-8")
    return go


def schema_without(predicate, subject=None):
    gg = Graph()
    gg.parse(data=SCHEMA_TEXT, format="turtle")
    n = len(gg)
    gg.remove((subject, predicate, None))
    assert len(gg) < n, f"fixture drift: nothing to remove for {predicate}"
    return gg.serialize(format="turtle")


def drop_file(name):
    def go(d):
        (d / name).unlink()
    return go


with tempfile.TemporaryDirectory() as tmp:
    rc, msg = gate(tmp)
    check(rc == 0 and "OK: architecture gate passed" in msg, "CONTROL real data -> exit 0", msg)
    must_fail("derived property stored",
              *gate(tmp, plant="spf:job-function-engineer spf:jobFunctionRequiresSkill spf:skill-planted .\n"
                               "spf:skill-planted a spf:Skill .\n"),
              "is derived by property chain and must not be stored")
    # 0.36.0: jobFunctionRequiresActivity became DERIVED (duties' Responsible+Accountable).
    # It can never be stored again -- not from job_functions."Required Activities", not from
    # the agile per-role columns -- because the gate rejects any stored occurrence. This
    # killing test is the structural guarantee that replaces ADR-0004's drift allowlist.
    must_fail("derived jobFunctionRequiresActivity stored",
              *gate(tmp, plant="spf:job-function-engineer spf:jobFunctionRequiresActivity spf:activity-planted .\n"
                               "spf:activity-planted a spf:Activity .\n"),
              "is derived by property chain and must not be stored")
    must_fail("both directions of an inverse stored",
              *gate(tmp, plant="spf:skill-planted a spf:Skill ; spf:coreSkillOfDuty spf:duty-planted .\n"
                               "spf:duty-planted a spf:Duty .\n"),
              "both directions of an inverse pair are stored")
    must_fail("undeclared predicate",
              *gate(tmp, plant="spf:skill-planted a spf:Skill ; spf:notInTheSchema spf:skill-planted .\n"),
              "which the schema does not declare")
    must_fail("dangling link",
              *gate(tmp, plant="spf:duty-planted a spf:Duty ; spf:dutyCoreSkill spf:skill-nobody-typed .\n"),
              "which neither the data nor the schema types")
    must_fail("inverse of a derived property stored",
              *gate(tmp, plant="spf:skill-planted a spf:Skill ; "
                               "spf:foundationalSkillOfJobFunction spf:job-function-planted .\n"
                               "spf:job-function-planted a spf:JobFunction .\n"),
              "is the inverse of derived property")
    must_fail("undeclared class",
              *gate(tmp, plant="spf:thing-planted a spf:NotAClass .\n"),
              "a class the schema does not declare")
    must_fail("link to an individual of the wrong class",
              *gate(tmp, plant="spf:duty-planted a spf:Duty ; spf:dutyCoreSkill spf:deliverable-planted .\n"
                               "spf:deliverable-planted a spf:Deliverable .\n"),
              "the property's declared range")
    must_fail("literal on an object property",
              *gate(tmp, plant='spf:duty-planted a spf:Duty ; spf:dutyCoreSkill "not an individual" .\n'),
              "holds a literal")
    must_fail("literal on a property typed only through its parent",
              *gate(tmp, plant='spf:job-function-planted a spf:JobFunction ; '
                               'spf:jobFunctionComprisesDuty "not an individual" .\n'),
              "spf:jobFunctionComprisesDuty holds a literal")
    must_fail("wrong class, range inherited from the parent property",
              *gate(tmp, plant="spf:activity-planted a spf:Activity ; "
                               "spf:activityRequiresSkill spf:deliverable-planted .\n"
                               "spf:deliverable-planted a spf:Deliverable .\n"),
              "the property's declared range")
    must_fail("property used on a subject of the wrong class",
              *gate(tmp, plant="spf:skill-planted a spf:Skill ; spf:dutyCoreSkill spf:skill-planted .\n"),
              "the property's declared domain")
    must_fail("rollup stored on the parent of a derived property",
              *gate(tmp, plant="spf:job-function-planted a spf:JobFunction ; "
                               "spf:requiresSkill spf:skill-planted .\n"
                               "spf:skill-planted a spf:Skill .\n"),
              "storing it there would store a rollup")
    must_fail("a data file no chain reaches is missing",
              *gate(tmp, mutate=drop_file("practice-skill-distinction.ttl")),
              "the schema points at spf:practice-skill-distinction")
    must_fail("functional property with two values on one subject",
              *gate(tmp, plant="spf:workshop-planted a spf:Workshop ; "
                               "spf:workshopRunByDuty spf:duty-pa , spf:duty-pb .\n"
                               "spf:duty-pa a spf:Duty .\nspf:duty-pb a spf:Duty .\n"),
              "is declared functional but")
    must_fail("chain names an undeclared link",
              *gate(tmp, schema_text=swap(SCHEMA_TEXT, CORE_CHAIN,
                                          CORE_CHAIN.replace("dutyCoreSkill", "notDeclaredLink"))),
              "names spf:notDeclaredLink, which the schema does not declare")
    must_fail("chain emptied of its second link",
              *gate(tmp, mutate=strip_predicate("duties.ttl", "spf:dutyCoreSkill")),
              "chain derives nothing from the data")
    must_fail("a data file is missing",
              *gate(tmp, mutate=drop_file("job-functions.ttl")),
              "chain derives nothing from the data")
    must_fail("schema and data on different namespaces",
              *gate(tmp, schema_text=SCHEMA_TEXT.replace(NS, NS.replace("ns#", "ns2#"))),
              "uses no predicate in the schema's namespace")
    must_fail("no data files", *gate(tmp, empty=True), "no data files")
    must_fail("data files hold no triples", *gate(tmp, empty=True, plant=""), "hold no triples")
    must_fail("schema with no chains", *gate(tmp, schema_text=schema_without(OWL.propertyChainAxiom)),
              "declares no owl:propertyChainAxiom")
    must_fail("schema with no inverses", *gate(tmp, schema_text=schema_without(OWL.inverseOf)),
              "declares no owl:inverseOf")
    must_fail("schema with no spf prefix", *gate(tmp, schema_text=SCHEMA_TEXT.replace("spf:", "zzz:")),
              "no '@prefix spf:'")
    must_fail("schema file missing",
              *run([CHECK, "--schema", Path(tmp) / "nope.ttl", "--data-dir", REPO / "data"]),
              "schema not found")
    must_fail("unparsable data file", *gate(tmp, plant="this is not turtle\n"), "could not parse")

# =====================================================================
#  2. tools/build_duty_instances.py
# =====================================================================
print("build_duty_instances.py")

DUTY_LINK_COLS = ["Responsible Tasks", "Accountable Tasks", "Consulted Tasks", "Informed Tasks",
                  "Responsible Deliverables", "Skills Required For the Duty", "Foundational Skills"]
DUTY_BASE = {"Duty Name": "Test Duty", "Duty Description": "d",
             "What Does It Take for This Duty To Succeed?": "s",
             "Why Is This Duty Important to Project Success?": "i",
             "You Might Enjoy This Duty If...": "e",
             "Where Can I Learn More?": "ref https://example.com/x",
             "Responsible Tasks": "Alpha", "Accountable Tasks": "Alpha", "Consulted Tasks": "Alpha",
             "Informed Tasks": "Alpha", "Responsible Deliverables": "X",
             "Skills Required For the Duty": "One", "Foundational Skills": "One"}
# The one duty the generator allows to have empty link cells (ALLOWED_EMPTY).
EVERYONE = dict(DUTY_BASE, **{"Duty Name": "Everyone", "Informed Tasks": "",
                              "Skills Required For the Duty": "", "Foundational Skills": ""})
DUTY_TTL = {
    "activities.ttl": P + "spf:activity-alpha a spf:Activity ; spf:activityRequiresSkill spf:skill-one .\n"
                          "spf:activity-beta a spf:Activity .\n",
    "deliverables.ttl": P + "spf:deliverable-x a spf:Deliverable .\n",
    "skills.ttl": P + "spf:skill-one a spf:Skill .\n",
}


def duty(tmp, rows=None, drop=None, schema_text=None, **over):
    d = Path(tmp)
    for n, t in DUTY_TTL.items():
        (d / n).write_text(t, encoding="utf-8")
    if rows is None:
        rows = [dict(EVERYONE), dict(DUTY_BASE, **over)]
    write_csv(d / "duties.csv", [c for c in DUTY_BASE if c != drop], rows)
    write_csv(d / "deliverables.csv", ["Deliverable Name", "Duty Who Owns the Deliverable"],
              [{"Deliverable Name": "X", "Duty Who Owns the Deliverable": ""}])
    schema = SCHEMA
    if schema_text is not None:
        schema = d / "schema.ttl"
        schema.write_text(schema_text, encoding="utf-8")
    out = d / "out.ttl"
    out.unlink(missing_ok=True)  # so a file can only mean THIS run wrote it
    rc, msg = run([DUTY_GEN, "--duties-csv", d / "duties.csv", "--deliverables-csv", d / "deliverables.csv",
                   "--activities-ttl", d / "activities.ttl", "--deliverables-ttl", d / "deliverables.ttl",
                   "--skills-ttl", d / "skills.ttl", "--schema", schema, "--out", out])
    return rc, msg, out.exists()


def duty_chains_to_informed():
    t = SCHEMA_TEXT
    for first in ("dutyComprisesActivity", "dutyAccountableForActivity", "dutyConsultedOnActivity"):
        t = swap(t, f"( spf:{first} spf:activityRequiresSkill )",
                 "( spf:dutyInformedOfActivity spf:activityRequiresSkill )")
    return t


with tempfile.TemporaryDirectory() as tmp:
    rc, msg, wrote = duty(tmp)
    check(rc == 0 and wrote, "CONTROL valid duties -> exit 0 + file", msg)
    rc, msg, wrote = duty(tmp, **{"Responsible Tasks": "Beta", "Consulted Tasks": "Beta"})
    check(rc == 0 and wrote, "CONTROL one R/A/C activity has a skill -> exit 0 + file", msg)
    for col in DUTY_LINK_COLS:
        rc, msg, wrote = duty(tmp, **{col: ""})
        must_fail(f"emptied cell '{col}'", rc, msg, "empty link cell", wrote)
    rc, msg, wrote = duty(tmp, rows=[dict(EVERYONE, **{"Informed Tasks": "Alpha"}), dict(DUTY_BASE)])
    must_fail("allow-listed cell no longer empty", rc, msg, "ALLOWED_EMPTY is stale", wrote)
    rc, msg, wrote = duty(tmp, rows=[dict(DUTY_BASE)])
    must_fail("allow-listed duty gone", rc, msg, "ALLOWED_EMPTY is stale", wrote)
    rc, msg, wrote = duty(tmp, **{"Responsible Tasks": "Beta", "Accountable Tasks": "Beta",
                                  "Consulted Tasks": "Beta"})
    must_fail("no R/A/C activity has a skill", rc, msg, "derive zero skills", wrote)
    # Gate 6 must follow the schema's own dutyRequiresSkill chains.
    rc, msg, wrote = duty(tmp, **{"Informed Tasks": "Beta"})
    check(rc == 0 and wrote, "CONTROL Informed activity has no skill, real schema -> exit 0 + file", msg)
    rc, msg, wrote = duty(tmp, schema_text=duty_chains_to_informed(), **{"Informed Tasks": "Beta"})
    must_fail("schema skill chains repointed to Informed", rc, msg, "derive zero skills", wrote)
    rc, msg, wrote = duty(tmp, schema_text=schema_without(
        OWL.propertyChainAxiom, g.namespace_manager.expand_curie("spf:dutyRequiresSkill")))
    must_fail("schema skill chains removed", rc, msg, "declares no property chain for spf:dutyRequiresSkill", wrote)
    rc, msg, wrote = duty(tmp, schema_text=swap(
        SCHEMA_TEXT, "( spf:dutyConsultedOnActivity spf:activityRequiresSkill )",
        "( spf:dutyConsultedOnActivity spf:activityInvolvesPractice )"))
    must_fail("schema skill chain malformed", rc, msg, "is not (an owned duty->activity link)", wrote)
    blank = dict(DUTY_BASE, **{"Duty Name": ""})
    for label, kw, needle in [
        ("unknown activity", {"Accountable Tasks": "Nope"}, "unknown activity"),
        ("unknown deliverable", {"Responsible Deliverables": "Nope"}, "unknown deliverable"),
        ("unknown core skill", {"Skills Required For the Duty": "Nope"}, "unknown skill"),
        ("empty prose", {"Duty Description": ""}, "missing prose"),
        ("no learn-more URL", {"Where Can I Learn More?": "no link"}, "missing learn-more URL"),
        ("name slugs to empty", {"Duty Name": "!!!"}, "empty slug"),
        ("column removed", {"drop": "Foundational Skills"}, "missing consumed column"),
        ("row with data, blank name", {"rows": [dict(EVERYONE), dict(DUTY_BASE), blank]}, "blank 'Duty Name'"),
        ("duplicate name", {"rows": [dict(EVERYONE), dict(DUTY_BASE), dict(DUTY_BASE)]}, "duplicate duty"),
    ]:
        rc, msg, wrote = duty(tmp, **kw)
        must_fail(label, rc, msg, needle, wrote)

# =====================================================================
#  3. tools/build_jobfunction_instances.py
# =====================================================================
print("build_jobfunction_instances.py")

ALT = "Other Job Titles You May See in the World"
JF_BASE = {"Job Function": "Test JF", "Job Function Description": "d",
           "You May Like This Job Function If...": "e", ALT: "T1, T2",
           "Associated Duties": "D", "Required Activities": "Alpha",
           "Skills Required for the Role": "One", "Foundational Skills": "Two",
           "Responsible Deliverables": "X", "Practices": "P"}
JF_TTL = {
    "skills.ttl": P + "spf:skill-one a spf:Skill .\nspf:skill-two a spf:Skill .\n",
    "practices.ttl": P + "spf:practice-p a spf:Practice .\n",
    "activities.ttl": P + "spf:activity-alpha a spf:Activity ; spf:activityInvolvesPractice spf:practice-p .\n",
    "deliverables.ttl": P + "spf:deliverable-x a spf:Deliverable .\nspf:deliverable-y a spf:Deliverable .\n",
    "duties.ttl": P + "spf:duty-d a spf:Duty ; spf:dutyResponsibleForDeliverable spf:deliverable-x ; "
                      "spf:dutyCoreSkill spf:skill-one ; spf:dutyFoundationalSkill spf:skill-two .\n",
}


def jf(tmp, rows=None, drop=None, schema_text=None, ttl=None, **over):
    d = Path(tmp)
    for n, t in dict(JF_TTL, **(ttl or {})).items():
        (d / n).write_text(t, encoding="utf-8")
    if rows is None:
        rows = [dict(JF_BASE, **over)]
    write_csv(d / "jf.csv", [c for c in JF_BASE if c != drop], rows)
    schema = SCHEMA
    if schema_text is not None:
        schema = d / "schema.ttl"
        schema.write_text(schema_text, encoding="utf-8")
    out = d / "out.ttl"
    out.unlink(missing_ok=True)
    rc, msg = run([JF_GEN, "--job-functions-csv", d / "jf.csv", "--skills-ttl", d / "skills.ttl",
                   "--practices-ttl", d / "practices.ttl", "--activities-ttl", d / "activities.ttl",
                   "--deliverables-ttl", d / "deliverables.ttl", "--duties-ttl", d / "duties.ttl",
                   "--schema", schema, "--out", out])
    return rc, msg, out.exists()


with tempfile.TemporaryDirectory() as tmp:
    rc, msg, wrote = jf(tmp)
    check(rc == 0 and wrote, "CONTROL valid job function -> exit 0 + file", msg)
    blank = dict(JF_BASE, **{"Job Function": ""})
    for label, kw, needle in [
        ("empty prose", {"Job Function Description": ""}, "missing prose"),
        ("empty alternate titles", {ALT: ""}, "missing prose or alternate titles"),
        ("title column removed", {"drop": ALT}, "missing consumed column"),
        ("derived column removed", {"drop": "Foundational Skills"}, "missing consumed column"),
        ("row with data, blank name", {"rows": [dict(JF_BASE), blank]}, "blank 'Job Function'"),
        ("duplicate name", {"rows": [dict(JF_BASE), dict(JF_BASE)]}, "duplicate job function"),
        ("name slugs to empty", {"Job Function": "!!!"}, "empty slug"),
        ("unknown duty", {"Associated Duties": "Nope"}, "unknown duty"),
        # The one owned link is now the duties; emptying it trips gate 4.
        ("empty owned link", {"Associated Duties": ""}, "missing a required owned link"),
        ("required skills unfaithful", {"Skills Required for the Role": "One,Two"}, "derivation NOT faithful"),
        ("foundational unfaithful", {"Foundational Skills": ""}, "derivation NOT faithful"),
        ("deliverables unfaithful", {"Responsible Deliverables": "X,Y"}, "derivation NOT faithful"),
        # ("Required Activities" and "Practices" are no longer consumed: jobFunctionRequiresActivity
        # and jobFunctionInvolvesPractice are derived purely in the schema from the duties' R+A
        # activities, so there is no column for the generator to prove-and-drop. The gate's
        # per-chain ">=1 link" check and the derived-must-not-be-stored killing test cover them.)
        ("unknown stored skill", {"Skills Required for the Role": "Zed"}, "unknown skill"),
        # The proof must be about the schema's own chains, not a private copy.
        ("schema chain removed",
         {"schema_text": swap(SCHEMA_TEXT, " ;\n    " + CORE_CHAIN + " .", " .")},
         "exactly one two-link property chain"),
        ("schema chain duplicated",
         {"schema_text": swap(SCHEMA_TEXT, CORE_CHAIN + " .", CORE_CHAIN + " ;\n    "
                              "owl:propertyChainAxiom ( spf:jobFunctionComprisesDuty spf:dutyFoundationalSkill ) .")},
         "exactly one two-link property chain"),
        ("schema chain repointed to another list",
         {"schema_text": swap(SCHEMA_TEXT, CORE_CHAIN, CORE_CHAIN.replace("dutyCoreSkill", "dutyFoundationalSkill"))},
         "derivation NOT faithful"),
        ("schema chain has three links",
         {"schema_text": swap(SCHEMA_TEXT, CORE_CHAIN, CORE_CHAIN[:-2] + " spf:hasPrerequisiteSkill )")},
         "exactly one two-link property chain"),
        ("built data has no triples for a chain's second link",
         {"ttl": {"duties.ttl": P + "spf:duty-d a spf:Duty ; spf:dutyResponsibleForDeliverable "
                                "spf:deliverable-x ; spf:dutyFoundationalSkill spf:skill-two .\n"}},
         "no spf:dutyCoreSkill triples"),
        ("built data has no individuals of a class",
         {"ttl": {"practices.ttl": P}}, "no spf:Practice individuals"),
        ("schema chain starts at a link not written here",
         {"schema_text": swap(SCHEMA_TEXT, CORE_CHAIN, CORE_CHAIN.replace("jobFunctionComprisesDuty", "dutyComprisesActivity"))},
         "not an owned link written here"),
    ]:
        rc, msg, wrote = jf(tmp, **kw)
        must_fail(label, rc, msg, needle, wrote)

# =====================================================================
#  4. tools/build_workshop_instances.py
# =====================================================================
print("build_workshop_instances.py")

_spec = importlib.util.spec_from_file_location("ws_gen", WS_GEN)
ws_gen = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ws_gen)  # only to read its column tables and allow-list

WS_COLS = ([ws_gen.NAMECOL] + [c for c, _ in ws_gen.PROSE] + [c[0] for c in ws_gen.CONTROLLED]
           + [c for c, _ in ws_gen.URLS] + [l[0] for l in ws_gen.LINKS] + [d[0] for d in ws_gen.DERIVED])
WS_BASE = {c: "some text" for c, _ in ws_gen.PROSE}
WS_BASE.update({
    ws_gen.NAMECOL: "Test Workshop",
    "Does a Trainer Facilitate This Workshop At Tech Fleet?": "Always",
    "When Does It Happen in the Project Phase?": "Kickoff",
    "What Week Does It Typically Happen In Tech Fleet Projects?": "Sprint 1",
    "Public Workshop Link": "https://example.com/template",
    "Example Workshop": "https://example.com/example",
    "Where Can I Learn More?": "https://example.com/more",
    "Practices That This Workshop Teaches": "P",
    "What Duty Runs This Workshop?": "D",
    "Deliverable the Workshop Produces": "X",
    "Related Activities": "Alpha",
    "Related Workshop Skills": "One",
})
DELIV = "Deliverable the Workshop Produces"


def allowed_rows():
    """One row per ALLOWED_EMPTY workshop, blank exactly where the list allows."""
    rows = []
    for sl, cols in ws_gen.ALLOWED_EMPTY.items():
        r = dict(WS_BASE, **{ws_gen.NAMECOL: sl.replace("-", " ")})
        for c in cols:
            r[c] = ""
        if DELIV in cols:  # no deliverable -> the chains derive nothing
            r["Related Activities"] = r["Related Workshop Skills"] = ""
        rows.append(r)
    return rows


WS_TTL = {
    "skills.ttl": P + "spf:skill-one a spf:Skill .\nspf:skill-two a spf:Skill .\n",
    "practices.ttl": P + "spf:practice-p a spf:Practice .\n",
    "activities.ttl": P + "spf:activity-alpha a spf:Activity ; spf:activityRequiresSkill spf:skill-one ; "
                          "spf:activityInvolvesPractice spf:practice-p .\nspf:activity-beta a spf:Activity .\n",
    "deliverables.ttl": P + "spf:deliverable-x a spf:Deliverable ; "
                            "spf:deliverableRequiresActivity spf:activity-alpha .\n",
    "duties.ttl": P + "spf:duty-d a spf:Duty .\nspf:duty-e a spf:Duty .\n",
}
WS_SKILL_CHAIN = ("owl:propertyChainAxiom ( spf:workshopProducesDeliverable "
                  "spf:deliverableRequiresActivity spf:activityRequiresSkill )")


def workshop(tmp, rows=None, drop=None, schema_text=None, ttl=None, mirror=None, remove=None,
             raw_workshops=None, empty_mirror=None, **over):
    src, data = Path(tmp) / "src", Path(tmp) / "data"
    for d in (src, data):
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir()
    for n, t in dict(WS_TTL, **(ttl or {})).items():
        (data / n).write_text(t, encoding="utf-8")
    if rows is None:
        rows = allowed_rows() + [dict(WS_BASE, **over)]
    write_csv(src / "workshops.csv", [c for c in WS_COLS if c != drop], rows)
    if raw_workshops is not None:  # overwrite with raw bytes (e.g. an undecodable file)
        (src / "workshops.csv").write_bytes(raw_workshops)
    # Mirror files: by default they agree with the FIRST value of each link cell
    # of the valid base rows, so a case that edits a workshop row must also say
    # what the mirror holds if it wants them to keep agreeing.
    base = allowed_rows() + [dict(WS_BASE)]
    for col, _prop, _kind, mfile, mname, mcol in ws_gen.LINKS:
        target = {"practices.csv": "P", "duties.csv": "D", "deliverables.csv": "X"}[mfile]
        cell = ",".join(f'"{r[ws_gen.NAMECOL]}"' for r in base if r[col])
        fields, row = [mname, mcol], {mname: target, mcol: cell}
        if mirror and mfile in mirror:
            fields, row = mirror[mfile](fields, row)
        write_csv(src / mfile, fields, [] if mfile == empty_mirror else [row])
    if remove:
        (src / remove).unlink()
    schema = SCHEMA
    if schema_text is not None:
        schema = Path(tmp) / "schema.ttl"
        schema.write_text(schema_text, encoding="utf-8")
    out = Path(tmp) / "out.ttl"
    out.unlink(missing_ok=True)
    rc, msg = run([WS_GEN, "--src-dir", src, "--data-dir", data, "--schema", schema, "--out", out])
    return rc, msg, out.exists()


def drop_test_workshop(fields, row):
    col = fields[1]
    return fields, dict(row, **{col: row[col].replace(',"Test Workshop"', "")})


def add_stray_text(fields, row):
    col = fields[1]
    return fields, dict(row, **{col: row[col] + ",Not A Workshop"})


def rename_mirror_column(fields, row):
    return [fields[0], "Renamed"], {fields[0]: row[fields[0]], "Renamed": row[fields[1]]}


with tempfile.TemporaryDirectory() as tmp:
    rc, msg, wrote = workshop(tmp)
    check(rc == 0 and wrote, "CONTROL valid workshops -> exit 0 + file", msg)
    blank = dict(WS_BASE, **{ws_gen.NAMECOL: ""})
    one_allowed = next(iter(ws_gen.ALLOWED_EMPTY))
    refilled = [dict(r, **{DELIV: "X", "Related Activities": "Alpha", "Related Workshop Skills": "One"})
                if slug_of(r[ws_gen.NAMECOL]) == one_allowed else r for r in allowed_rows()]
    for label, kw, needle in [
        ("column removed", {"drop": "Workshop Goals"}, "missing consumed column"),
        ("derived column removed", {"drop": "Related Activities"}, "missing consumed column"),
        ("row with data, blank name", {"rows": allowed_rows() + [dict(WS_BASE), blank]}, "blank 'Workshop Name'"),
        ("duplicate name", {"rows": allowed_rows() + [dict(WS_BASE), dict(WS_BASE)]}, "duplicate workshop"),
        ("name slugs to empty", {ws_gen.NAMECOL: "!!!"}, "empty slug"),
        ("emptied written field", {"Workshop Goals": ""}, "empty cell"),
        ("emptied fixed-choice cell", {"When Does It Happen in the Project Phase?": ""}, "empty cell"),
        ("emptied link out", {"Public Workshop Link": ""}, "empty cell"),
        ("emptied owned link", {"Practices That This Workshop Teaches": ""}, "empty cell"),
        ("allow-listed cell no longer empty", {"rows": refilled + [dict(WS_BASE)]}, "ALLOWED_EMPTY is stale"),
        ("allow-listed workshop gone", {"rows": allowed_rows()[1:] + [dict(WS_BASE)]}, "ALLOWED_EMPTY is stale"),
        ("unknown practice", {"Practices That This Workshop Teaches": "Nope"}, "unknown practice"),
        ("unknown duty", {"What Duty Runs This Workshop?": "Nope"}, "unknown duty"),
        ("functional link with two values", {"What Duty Runs This Workshop?": "D,E"},
         "a functional link column names more than one value"),
        ("fixed-choice value not in the schema", {"When Does It Happen in the Project Phase?": "Whenever"},
         "fixed-choice value not defined in the schema"),
        ("malformed link", {"Example Workshop": "not a url"}, "not a well-formed http(s) URL"),
        ("mirror lacks a pair", {"mirror": {"practices.csv": drop_test_workshop}}, "mirror disagrees"),
        ("mirror has stray text", {"mirror": {"deliverables.csv": add_stray_text}}, "not a workshop name"),
        ("mirror column missing", {"mirror": {"duties.csv": rename_mirror_column}}, "missing the mirror column"),
        ("mirror file missing", {"remove": "duties.csv"}, "input not found"),
        ("activities unfaithful", {"Related Activities": "Alpha,Beta"}, "derivation NOT faithful"),
        ("skills unfaithful", {"Related Workshop Skills": ""}, "derivation NOT faithful"),
        ("unknown stored skill", {"Related Workshop Skills": "Zed"}, "unknown skill"),
        ("schema chain removed",
         {"schema_text": swap(SCHEMA_TEXT, " ;\n    " + WS_SKILL_CHAIN + " .", " .")},
         "exactly one property chain"),
        ("schema chain repointed",
         {"schema_text": swap(SCHEMA_TEXT, WS_SKILL_CHAIN,
                              WS_SKILL_CHAIN.replace("activityRequiresSkill", "activityInvolvesPractice"))},
         "derivation NOT faithful"),
        ("schema chain starts at a link not written here",
         {"schema_text": swap(SCHEMA_TEXT, WS_SKILL_CHAIN,
                              WS_SKILL_CHAIN.replace("workshopProducesDeliverable", "dutyComprisesActivity"))},
         "not an owned link written here"),
        ("schema defines no values for a fixed choice",
         {"schema_text": schema_without(RDF.type, g.namespace_manager.expand_curie("spf:workshop-timing-kickoff"))
          .replace("workshop-timing-before-sprints-begin a", "workshop-timing-before-sprints-begin rdfs:seeAlso")
          .replace("workshop-timing-after-sprints-begin a", "workshop-timing-after-sprints-begin rdfs:seeAlso")},
         "no labelled spf:WorkshopTiming individuals"),
        ("schema gives two values the same label",
         {"schema_text": SCHEMA_TEXT + '\nspf:workshop-week-copy a spf:WorkshopWeek ; rdfs:label "Sprint 1"@en .\n'},
         "individuals the label"),
        ("built data has no triples for a chain link",
         {"ttl": {"deliverables.ttl": P + "spf:deliverable-x a spf:Deliverable .\n"}},
         "no spf:deliverableRequiresActivity triples"),
        ("built data has no individuals of a class",
         {"ttl": {"practices.ttl": P}}, "no spf:Practice individuals"),
        ("header-only workshops.csv (no rows)", {"rows": []}, "no workshops found in source"),
        ("undecodable workshops.csv", {"raw_workshops": b"Workshop Name\n\x81\x81 bad bytes\n"},
         "could not decode"),
        ("schema with no spf prefix declaration",
         {"schema_text": SCHEMA_TEXT.replace("@prefix spf:", "@prefix zzz:", 1)},
         "no '@prefix spf:' line found"),
        ("unparsable schema",
         {"schema_text": "@prefix spf: <https://x/ns#> .\nthis is not turtle\n"},
         "could not parse schema"),
        ("schema chain cut to one link",
         {"schema_text": swap(SCHEMA_TEXT, WS_SKILL_CHAIN,
                              "owl:propertyChainAxiom ( spf:workshopProducesDeliverable )")},
         "exactly one property chain"),
        ("mirror file has only a header (no rows)", {"empty_mirror": "duties.csv"}, "has no rows"),
    ]:
        rc, msg, wrote = workshop(tmp, **kw)
        must_fail(label, rc, msg, needle, wrote)

# =====================================================================
#  5. tools/build_workshop_section_instances.py
# =====================================================================
print("build_workshop_section_instances.py")

WSEC_GEN = REPO / "tools" / "build_workshop_section_instances.py"
SEC_COLS = ["id", "Unique ID", "Workshop", "Order", "Section / Prompt", "What Goes Here"]
WK_COLS = ["Workshop Name", "Workshop Template Sections"]
SEC_FUNCTIONAL = ('spf:sectionOfWorkshop a owl:ObjectProperty, owl:FunctionalProperty ; '
                  'rdfs:label "section of workshop"')
# The parent property's constraint line and the order property's declaration,
# each a unique substring of the real schema, so a test can drop one part.
SEC_PARENT_CON = ("rdfs:domain spf:WorkshopTemplateSection ; rdfs:range spf:Workshop ; "
                  "owl:inverseOf spf:workshopHasTemplateSection .")
SEC_ORDER_DECL = 'spf:sectionOrder a owl:DatatypeProperty ; rdfs:label "section order"'
SEC_ORDER_CON = "rdfs:domain spf:WorkshopTemplateSection ; rdfs:range xsd:integer ."
WSEC_TTL_OK = P + "spf:workshop-alpha-workshop a spf:Workshop .\n"


def sec_row(uid, workshop="Alpha Workshop", order=None, label="Sec", comment="what"):
    return {"id": str(uid), "Unique ID": str(uid), "Workshop": workshop,
            "Order": str(order if order is not None else uid),
            "Section / Prompt": label, "What Goes Here": comment}


def sec_base():
    return [sec_row(1, order=1), sec_row(2, order=2)]


def wk_base():
    return [{"Workshop Name": "Alpha Workshop", "Workshop Template Sections": "1,2"}]


def section(tmp, sec=None, wk=None, ttl=None, schema_text=None, drop=None,
            remove=None, raw_sections=None):
    src, data = Path(tmp) / "src", Path(tmp) / "data"
    for d in (src, data):
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir()
    (data / "workshops.ttl").write_text(WSEC_TTL_OK if ttl is None else ttl, encoding="utf-8")
    write_csv(src / "workshop_template_sections.csv", [c for c in SEC_COLS if c != drop],
              sec_base() if sec is None else sec)
    if raw_sections is not None:
        (src / "workshop_template_sections.csv").write_bytes(raw_sections)
    write_csv(src / "workshops.csv", WK_COLS, wk_base() if wk is None else wk)
    if remove:
        (data / remove if remove.endswith(".ttl") else src / remove).unlink()
    schema = SCHEMA
    if schema_text is not None:
        schema = Path(tmp) / "schema.ttl"
        schema.write_text(schema_text, encoding="utf-8")
    out = Path(tmp) / "out.ttl"
    out.unlink(missing_ok=True)
    rc, msg = run([WSEC_GEN, "--src-dir", src, "--data-dir", data, "--schema", schema, "--out", out])
    return rc, msg, out.exists()


with tempfile.TemporaryDirectory() as tmp:
    rc, msg, wrote = section(tmp)
    check(rc == 0 and wrote, "CONTROL valid sections -> exit 0 + file", msg)
    for label, kw, needle in [
        ("workshops.ttl missing", {"remove": "workshops.ttl"}, "input not found"),
        ("schema parent not functional",
         {"schema_text": swap(SCHEMA_TEXT, SEC_FUNCTIONAL,
                              SEC_FUNCTIONAL.replace(", owl:FunctionalProperty", ""))},
         "must be owl:FunctionalProperty"),
        ("schema parent not an ObjectProperty",
         {"schema_text": swap(SCHEMA_TEXT, SEC_FUNCTIONAL,
                              SEC_FUNCTIONAL.replace("owl:ObjectProperty, ", ""))},
         "as an owl:ObjectProperty"),
        ("schema parent range not Workshop",
         {"schema_text": swap(SCHEMA_TEXT, SEC_PARENT_CON,
                              SEC_PARENT_CON.replace("rdfs:range spf:Workshop ; ", ""))},
         "must have rdfs:range spf:Workshop"),
        ("schema parent domain not the section class",
         {"schema_text": swap(SCHEMA_TEXT, SEC_PARENT_CON,
                              SEC_PARENT_CON.replace("rdfs:domain spf:WorkshopTemplateSection ; ", ""))},
         "spf:sectionOfWorkshop must have rdfs:domain"),
        ("schema parent not inverseOf the workshop side",
         {"schema_text": swap(SCHEMA_TEXT, SEC_PARENT_CON,
                              SEC_PARENT_CON.replace(" ; owl:inverseOf spf:workshopHasTemplateSection", ""))},
         "must be owl:inverseOf spf:workshopHasTemplateSection"),
        ("schema order not a DatatypeProperty",
         {"schema_text": swap(SCHEMA_TEXT, SEC_ORDER_DECL,
                              SEC_ORDER_DECL.replace("owl:DatatypeProperty", "owl:ObjectProperty"))},
         "as an owl:DatatypeProperty"),
        ("schema order domain not the section class",
         {"schema_text": swap(SCHEMA_TEXT, SEC_ORDER_CON,
                              SEC_ORDER_CON.replace("rdfs:domain spf:WorkshopTemplateSection ; ", ""))},
         "spf:sectionOrder must have rdfs:domain"),
        ("schema lacks the section class",
         {"schema_text": swap(SCHEMA_TEXT, "spf:WorkshopTemplateSection a owl:Class",
                              "spf:WorkshopTemplateSection a owl:Thing")},
         "as an owl:Class"),
        ("workshops.ttl types no Workshop individuals", {"ttl": P}, "types no spf:Workshop individuals"),
        ("schema with no spf prefix",
         {"schema_text": SCHEMA_TEXT.replace("@prefix spf:", "@prefix zzz:", 1)},
         "no '@prefix spf:' line found"),
        ("unparsable schema",
         {"schema_text": "@prefix spf: <https://x/ns#> .\nthis is not turtle\n"},
         "could not parse schema"),
        ("header-only section file", {"sec": []}, "workshop_template_sections.csv has no rows"),
        ("header-only workshops file", {"wk": []}, "workshops.csv has no rows"),
        ("section column removed", {"drop": "What Goes Here"}, "is missing column"),
        ("id vs Unique ID disagree",
         {"sec": [dict(sec_row(1, order=1), id="9"), sec_row(2, order=2)]},
         "section id mirror disagrees"),
        ("non-integer Unique ID",
         {"sec": [{"id": "x1", "Unique ID": "x1", "Workshop": "Alpha Workshop", "Order": "1",
                   "Section / Prompt": "Sec", "What Goes Here": "what"}, sec_row(2, order=2)]},
         "'Unique ID' is not a positive integer"),
        ("duplicate Unique ID", {"sec": sec_base() + [sec_row(1, order=1)]},
         "duplicate section Unique ID"),
        ("empty label", {"sec": [dict(sec_row(1, order=1), **{"Section / Prompt": ""}), sec_row(2, order=2)]},
         "empty 'Section / Prompt'"),
        ("empty comment", {"sec": [dict(sec_row(1, order=1), **{"What Goes Here": ""}), sec_row(2, order=2)]},
         "empty 'What Goes Here'"),
        ("empty Workshop mirror", {"sec": [dict(sec_row(1, order=1), Workshop=""), sec_row(2, order=2)]},
         "empty 'Workshop' mirror"),
        ("non-integer Order", {"sec": [dict(sec_row(1), Order="x"), sec_row(2, order=2)]},
         "'Order' is not a positive integer"),
        ("workshop list has non-id text",
         {"wk": [{"Workshop Name": "Alpha Workshop", "Workshop Template Sections": "1,2,foo"}]},
         "section list has non-id text"),
        ("id listed by two workshops",
         {"wk": wk_base() + [{"Workshop Name": "Beta Workshop", "Workshop Template Sections": "2"}]},
         "listed by two workshops"),
        ("one workshop lists an id twice",
         {"wk": [{"Workshop Name": "Alpha Workshop", "Workshop Template Sections": "1,2,2"}]},
         "lists section id 2 more than once"),
        ("section no workshop lists",
         {"sec": sec_base() + [sec_row(3, order=3)]}, "disagree on which sections exist"),
        ("owning workshop has no built individual",
         {"ttl": P + "spf:workshop-other a spf:Workshop .\n"}, "no built spf:Workshop"),
        ("membership mirror disagrees",
         {"sec": [dict(sec_row(1, order=1), Workshop="Wrong Workshop"), sec_row(2, order=2)]},
         "membership mirror disagrees"),
        ("order mirror disagrees",
         {"sec": [dict(sec_row(1), Order="5"), sec_row(2, order=2)]}, "order mirror disagrees"),
        ("duplicate workshop name merges rows and would drop sections",
         {"wk": [{"Workshop Name": "Alpha Workshop", "Workshop Template Sections": "1"},
                 {"Workshop Name": "Alpha  Workshop", "Workshop Template Sections": "2"}],
          "sec": [sec_row(1, order=1), sec_row(2, workshop="Alpha  Workshop", order=1)]},
         "duplicate workshop name"),
        ("two workshop names collide to one slug",
         {"wk": [{"Workshop Name": "Alpha Workshop!", "Workshop Template Sections": "1"},
                 {"Workshop Name": "Alpha Workshop?", "Workshop Template Sections": "2"}],
          "sec": [sec_row(1, workshop="Alpha Workshop!", order=1),
                  sec_row(2, workshop="Alpha Workshop?", order=1)]},
         "collide to one slug"),
        ("row with data but a blank Unique ID (would be dropped)",
         {"sec": [dict(sec_row(1, order=1), **{"Unique ID": ""}), sec_row(2, order=2)]},
         "row has data but a blank"),
        ("undecodable section file", {"raw_sections": b"Unique ID\n\x81\x81 bad bytes\n"},
         "could not decode"),
        ("workshop name slugs to empty",
         {"wk": [{"Workshop Name": "!!!", "Workshop Template Sections": "1,2"}]}, "produces an empty slug"),
        ("unparsable workshops.ttl", {"ttl": "@@@ not turtle @@@\n"}, "could not parse"),
    ]:
        rc, msg, wrote = section(tmp, **kw)
        must_fail(label, rc, msg, needle, wrote)

# =====================================================================
#  6. tools/build_workshop_step_instances.py
# =====================================================================
print("build_workshop_step_instances.py")

STEP_GEN = REPO / "tools" / "build_workshop_step_instances.py"
STEP_COLS = ["id", "Workshop Step Unique ID", "Workshop", "Order", "Step Title",
             "Do This Now", "Done When", "Time Box",
             "Prompts / Questions", "Output of This Step", "Tips & Pitfalls"]
WK_STEP_COLS = ["Workshop Name", "Workshop Steps"]
STEP_FUNCTIONAL = ('spf:stepOfWorkshop a owl:ObjectProperty, owl:FunctionalProperty ; '
                   'rdfs:label "step of workshop"')
STEP_PARENT_CON = ("rdfs:domain spf:WorkshopStep ; rdfs:range spf:Workshop ; "
                   "owl:inverseOf spf:workshopHasStep .")
STEP_ORDER_DECL = 'spf:stepOrder a owl:DatatypeProperty ; rdfs:label "step order"'
STEP_ORDER_CON = "rdfs:domain spf:WorkshopStep ; rdfs:range xsd:integer ."
STEP_PROSE_DECL = 'spf:stepDoThisNow a owl:DatatypeProperty ; rdfs:label "step do this now"'


def step_row(uid, workshop="Alpha Workshop", order=None):
    return {"id": str(uid), "Workshop Step Unique ID": str(uid), "Workshop": workshop,
            "Order": str(order if order is not None else uid), "Step Title": "Title",
            "Do This Now": "do", "Done When": "done", "Time Box": "5 min",
            "Prompts / Questions": "q", "Output of This Step": "o", "Tips & Pitfalls": "t"}


def step_base():
    return [step_row(1, order=1), step_row(2, order=2)]


def wk_step_base():
    return [{"Workshop Name": "Alpha Workshop", "Workshop Steps": "1,2"}]


def step(tmp, st=None, wk=None, ttl=None, schema_text=None, drop=None, remove=None, raw_steps=None):
    src, data = Path(tmp) / "src", Path(tmp) / "data"
    for d in (src, data):
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir()
    (data / "workshops.ttl").write_text(WSEC_TTL_OK if ttl is None else ttl, encoding="utf-8")
    write_csv(src / "workshop_steps.csv", [c for c in STEP_COLS if c != drop],
              step_base() if st is None else st)
    if raw_steps is not None:
        (src / "workshop_steps.csv").write_bytes(raw_steps)
    write_csv(src / "workshops.csv", WK_STEP_COLS, wk_step_base() if wk is None else wk)
    if remove:
        (data / remove if remove.endswith(".ttl") else src / remove).unlink()
    schema = SCHEMA
    if schema_text is not None:
        schema = Path(tmp) / "schema.ttl"
        schema.write_text(schema_text, encoding="utf-8")
    out = Path(tmp) / "out.ttl"
    out.unlink(missing_ok=True)
    rc, msg = run([STEP_GEN, "--src-dir", src, "--data-dir", data, "--schema", schema, "--out", out])
    return rc, msg, out.exists()


with tempfile.TemporaryDirectory() as tmp:
    rc, msg, wrote = step(tmp)
    check(rc == 0 and wrote, "CONTROL valid steps -> exit 0 + file", msg)
    opt_blank = [dict(step_row(1, order=1), **{"Prompts / Questions": "", "Output of This Step": "",
                                               "Tips & Pitfalls": ""}), step_row(2, order=2)]
    rc, msg, wrote = step(tmp, st=opt_blank)
    check(rc == 0 and wrote, "optional fields blank still -> exit 0 + file", msg)
    for label, kw, needle in [
        ("workshops.ttl missing", {"remove": "workshops.ttl"}, "input not found"),
        ("schema parent not functional",
         {"schema_text": swap(SCHEMA_TEXT, STEP_FUNCTIONAL,
                              STEP_FUNCTIONAL.replace(", owl:FunctionalProperty", ""))},
         "must be owl:FunctionalProperty"),
        ("schema parent not an ObjectProperty",
         {"schema_text": swap(SCHEMA_TEXT, STEP_FUNCTIONAL,
                              STEP_FUNCTIONAL.replace("owl:ObjectProperty, ", ""))},
         "as an owl:ObjectProperty"),
        ("schema parent range not Workshop",
         {"schema_text": swap(SCHEMA_TEXT, STEP_PARENT_CON,
                              STEP_PARENT_CON.replace("rdfs:range spf:Workshop ; ", ""))},
         "must have rdfs:range spf:Workshop"),
        ("schema parent domain not the step class",
         {"schema_text": swap(SCHEMA_TEXT, STEP_PARENT_CON,
                              STEP_PARENT_CON.replace("rdfs:domain spf:WorkshopStep ; ", ""))},
         "spf:stepOfWorkshop must have rdfs:domain"),
        ("schema parent not inverseOf the workshop side",
         {"schema_text": swap(SCHEMA_TEXT, STEP_PARENT_CON,
                              STEP_PARENT_CON.replace(" ; owl:inverseOf spf:workshopHasStep", ""))},
         "must be owl:inverseOf spf:workshopHasStep"),
        ("schema order not a DatatypeProperty",
         {"schema_text": swap(SCHEMA_TEXT, STEP_ORDER_DECL,
                              STEP_ORDER_DECL.replace("owl:DatatypeProperty", "owl:ObjectProperty"))},
         "spf:stepOrder as an owl:DatatypeProperty"),
        ("schema order domain not the step class",
         {"schema_text": swap(SCHEMA_TEXT, STEP_ORDER_CON,
                              STEP_ORDER_CON.replace("rdfs:domain spf:WorkshopStep ; ", ""))},
         "spf:stepOrder must have rdfs:domain"),
        ("schema prose field not a DatatypeProperty",
         {"schema_text": swap(SCHEMA_TEXT, STEP_PROSE_DECL,
                              STEP_PROSE_DECL.replace("owl:DatatypeProperty", "owl:ObjectProperty"))},
         "spf:stepDoThisNow as an owl:DatatypeProperty"),
        ("schema lacks the step class",
         {"schema_text": swap(SCHEMA_TEXT, "spf:WorkshopStep a owl:Class",
                              "spf:WorkshopStep a owl:Thing")},
         "as an owl:Class"),
        ("workshops.ttl types no Workshop individuals", {"ttl": P}, "types no spf:Workshop individuals"),
        ("header-only step file", {"st": []}, "workshop_steps.csv has no rows"),
        ("header-only workshops file", {"wk": []}, "workshops.csv has no rows"),
        ("step column removed", {"drop": "Done When"}, "is missing column"),
        ("id vs Unique ID disagree",
         {"st": [dict(step_row(1, order=1), id="9"), step_row(2, order=2)]},
         "step id mirror disagrees"),
        ("non-integer Unique ID",
         {"st": [dict(step_row(1, order=1), **{"Workshop Step Unique ID": "x1"}), step_row(2, order=2)]},
         "'Workshop Step Unique ID' is not a positive integer"),
        ("duplicate Unique ID", {"st": step_base() + [step_row(1, order=1)]},
         "duplicate step"),
        ("empty title", {"st": [dict(step_row(1, order=1), **{"Step Title": ""}), step_row(2, order=2)]},
         "empty 'Step Title'"),
        ("empty required field", {"st": [dict(step_row(1, order=1), **{"Do This Now": ""}), step_row(2, order=2)]},
         "empty required field 'Do This Now'"),
        ("empty Workshop mirror", {"st": [dict(step_row(1, order=1), Workshop=""), step_row(2, order=2)]},
         "empty 'Workshop' mirror"),
        ("non-integer Order", {"st": [dict(step_row(1), Order="x"), step_row(2, order=2)]},
         "'Order' is not a positive integer"),
        ("workshop list has non-id text",
         {"wk": [{"Workshop Name": "Alpha Workshop", "Workshop Steps": "1,2,foo"}]},
         "step list has non-id text"),
        ("id listed by two workshops",
         {"wk": wk_step_base() + [{"Workshop Name": "Beta Workshop", "Workshop Steps": "2"}]},
         "listed by two workshops"),
        ("one workshop lists an id twice",
         {"wk": [{"Workshop Name": "Alpha Workshop", "Workshop Steps": "1,2,2"}]},
         "lists step id 2 more than once"),
        ("step no workshop lists",
         {"st": step_base() + [step_row(3, order=3)]}, "disagree on which steps exist"),
        ("owning workshop has no built individual",
         {"ttl": P + "spf:workshop-other a spf:Workshop .\n"}, "no built spf:Workshop"),
        ("membership mirror disagrees",
         {"st": [dict(step_row(1, order=1), Workshop="Wrong Workshop"), step_row(2, order=2)]},
         "membership mirror disagrees"),
        ("order mirror disagrees",
         {"st": [dict(step_row(1), Order="5"), step_row(2, order=2)]}, "order mirror disagrees"),
        ("duplicate workshop name merges rows and would drop steps",
         {"wk": [{"Workshop Name": "Alpha Workshop", "Workshop Steps": "1"},
                 {"Workshop Name": "Alpha  Workshop", "Workshop Steps": "2"}],
          "st": [step_row(1, order=1), step_row(2, workshop="Alpha  Workshop", order=1)]},
         "duplicate workshop name"),
        ("two workshop names collide to one slug",
         {"wk": [{"Workshop Name": "Alpha Workshop!", "Workshop Steps": "1"},
                 {"Workshop Name": "Alpha Workshop?", "Workshop Steps": "2"}],
          "st": [step_row(1, workshop="Alpha Workshop!", order=1),
                 step_row(2, workshop="Alpha Workshop?", order=1)]},
         "collide to one slug"),
        ("row with data but a blank Unique ID (would be dropped)",
         {"st": [dict(step_row(1, order=1), **{"Workshop Step Unique ID": ""}), step_row(2, order=2)]},
         "row has data but a blank"),
        ("undecodable step file", {"raw_steps": b"Workshop Step Unique ID\n\x81\x81 bad bytes\n"},
         "could not decode"),
        ("workshop name slugs to empty",
         {"wk": [{"Workshop Name": "!!!", "Workshop Steps": "1,2"}]}, "produces an empty slug"),
        ("schema with no spf prefix",
         {"schema_text": SCHEMA_TEXT.replace("@prefix spf:", "@prefix zzz:", 1)},
         "no '@prefix spf:' line found"),
        ("unparsable schema",
         {"schema_text": "@prefix spf: <https://x/ns#> .\nthis is not turtle\n"},
         "could not parse schema"),
        ("unparsable workshops.ttl", {"ttl": "@@@ not turtle @@@\n"}, "could not parse"),
    ]:
        rc, msg, wrote = step(tmp, **kw)
        must_fail(label, rc, msg, needle, wrote)

# =====================================================================
#  7. tools/build_methodology_instances.py
# =====================================================================
print("build_methodology_instances.py")

METH_GEN = REPO / "tools" / "build_methodology_instances.py"
METH_COLS = ["Agile Method Name", "Data Type", "Resource to Learn More",
             "When Is This Method Used?", "Who Created This Method?",
             "How Does This Method Compare to to Other Agile Methods?",
             "During While Kinds of Work Environments Is It Best to Use This Method?",
             "Steps to Perform the Method", "All Tasks Involving the Methodology",
             "Job Roles that Use the Method"]
METH_PROSE_DECL = ('spf:methodologyWhenUsed a owl:DatatypeProperty ; '
                   'rdfs:label "methodology when used"')
METH_DOMAIN = ('skos:definition "How this methodology compares to other agile methods."@en ; '
               'rdfs:domain spf:Methodology .')
# The owned tasks link's schema shape (methodology -> activity), for swap-based tests.
METH_LINK_DECL = ('spf:methodologyRequiresActivity a owl:ObjectProperty ; '
                  'rdfs:label "methodology requires activity"@en')
METH_LINK_DR = ('rdfs:domain spf:Methodology ; rdfs:range spf:Activity ;\n'
                '    owl:inverseOf spf:activityInvolvedInMethodology .')
# The owned roles link's schema shape (methodology -> job function), for swap-based tests.
METH_ROLE_DECL = ('spf:methodologyUsedByJobFunction a owl:ObjectProperty ; '
                  'rdfs:label "methodology used by job function"@en')
METH_ROLE_DR = ('rdfs:domain spf:Methodology ; rdfs:range spf:JobFunction ;\n'
                '    owl:inverseOf spf:jobFunctionUsesMethodology .')
# The built Activity A-Box the tasks link resolves against.
METH_ACT_TTL = P + "spf:activity-alpha a spf:Activity .\nspf:activity-beta a spf:Activity .\n"
# The built JobFunction A-Box the roles link resolves against: ALL nine ROLE_MAP
# targets must exist (the generator validates the whole curated map up front).
METH_JF_TARGETS = ["ux-designer", "ux-researcher", "ux-writer", "product-owner",
                   "product-manager", "business-analyst", "project-manager",
                   "engineer", "agile-coach"]
METH_JF_TTL = P + "".join(f"spf:job-function-{t} a spf:JobFunction .\n" for t in METH_JF_TARGETS)
# A roles cell that maps one discipline (-> engineer) and includes BOTH known-unmapped
# roles, so the generator's stale-allowlist check is satisfied in the control.
METH_ROLES = "Development,Solutions Architecture,Scrum Master"


def meth_row(name="Scrum Method", tasks="Alpha", roles=METH_ROLES):
    return {"Agile Method Name": name, "Data Type": "Methodology",
            "Resource to Learn More": "https://example.com/" + slug_of(name),
            "When Is This Method Used?": "when", "Who Created This Method?": "someone",
            "How Does This Method Compare to to Other Agile Methods?": "compare",
            "During While Kinds of Work Environments Is It Best to Use This Method?": "env",
            "Steps to Perform the Method": "steps",
            "All Tasks Involving the Methodology": tasks,
            "Job Roles that Use the Method": roles}


def meth_base():
    return [meth_row("Scrum Method"), meth_row("Kanban Method", tasks="Beta")]


def meth(tmp, rows=None, schema_text=None, drop=None, remove=None, raw=None,
         act_ttl=METH_ACT_TTL, no_act=False, jf_ttl=METH_JF_TTL, no_jf=False):
    src = Path(tmp) / "src"
    shutil.rmtree(src, ignore_errors=True)
    src.mkdir()
    write_csv(src / "agile_methodologies.csv", [c for c in METH_COLS if c != drop],
              meth_base() if rows is None else rows)
    if raw is not None:
        (src / "agile_methodologies.csv").write_bytes(raw)
    if remove:
        (src / remove).unlink()
    act = Path(tmp) / "activities.ttl"
    act.write_text(act_ttl, encoding="utf-8")
    if no_act:
        act.unlink()
    jf = Path(tmp) / "job-functions.ttl"
    jf.write_text(jf_ttl, encoding="utf-8")
    if no_jf:
        jf.unlink()
    schema = SCHEMA
    if schema_text is not None:
        schema = Path(tmp) / "schema.ttl"
        schema.write_text(schema_text, encoding="utf-8")
    out = Path(tmp) / "out.ttl"
    out.unlink(missing_ok=True)
    rc, msg = run([METH_GEN, "--src-dir", src, "--schema", schema,
                   "--activities-ttl", act, "--jobfunctions-ttl", jf, "--out", out])
    return rc, msg, out.exists()


with tempfile.TemporaryDirectory() as tmp:
    rc, msg, wrote = meth(tmp)
    check(rc == 0 and wrote, "CONTROL valid methodologies -> exit 0 + file", msg)
    ctrl_out = (Path(tmp) / "out.ttl").read_text(encoding="utf-8") if wrote else ""
    check("spf:methodologyRequiresActivity spf:activity-alpha" in ctrl_out,
          "CONTROL emits the methodology->activity link", ctrl_out[:200])
    check("spf:methodologyUsedByJobFunction spf:job-function-engineer" in ctrl_out,
          "CONTROL emits the methodology->jobfunction link (mapped role)", ctrl_out[:200])
    check("job-function-solutions" not in ctrl_out and "scrum-master" not in ctrl_out,
          "CONTROL does NOT link the known-unmapped roles", ctrl_out[:200])
    for label, kw, needle in [
        ("source csv missing", {"remove": "agile_methodologies.csv"}, "input not found"),
        ("activities file missing", {"no_act": True}, "input not found"),
        ("activities file has no Activity", {"act_ttl": P + "spf:skill-x a spf:Skill .\n"},
         "no spf:Activity individuals found"),
        ("jobfunctions file missing", {"no_jf": True}, "input not found"),
        ("jobfunctions file has no JobFunction", {"jf_ttl": P + "spf:skill-x a spf:Skill .\n"},
         "no spf:JobFunction individuals found"),
        ("ROLE_MAP target not a built JobFunction",
         {"jf_ttl": P + "".join(f"spf:job-function-{t} a spf:JobFunction .\n"
                                for t in METH_JF_TARGETS if t != "engineer")},
         "is not a built JobFunction"),
        ("roles column removed", {"drop": "Job Roles that Use the Method"},
         "is missing consumed column"),
        ("blank roles link",
         {"rows": [dict(meth_row("Scrum Method"), **{"Job Roles that Use the Method": ""}),
                   meth_row("Kanban Method", tasks="Beta")]}, "the owned roles link"),
        ("unrecognised role",
         {"rows": [meth_row("Scrum Method", roles="Nope,Solutions Architecture,Scrum Master"),
                   meth_row("Kanban Method", tasks="Beta")]},
         "neither in the curated"),
        ("role listed more than once in one cell",
         {"rows": [meth_row("Scrum Method", roles="Development,Development,Solutions Architecture,Scrum Master"),
                   meth_row("Kanban Method", tasks="Beta")]}, "listed more than once"),
        ("known-unmapped role no longer appears (stale allowlist)",
         {"rows": [meth_row("Scrum Method", roles="Development,Solutions Architecture"),
                   meth_row("Kanban Method", tasks="Beta", roles="Development,Solutions Architecture")]},
         "is stale"),
        ("every method's roles are all known-unmapped (corpus floor)",
         {"rows": [meth_row("Scrum Method", roles="Solutions Architecture,Scrum Master"),
                   meth_row("Kanban Method", tasks="Beta", roles="Solutions Architecture,Scrum Master")]},
         "no methodology resolved any job function"),
        ("schema roles link not an ObjectProperty",
         {"schema_text": swap(SCHEMA_TEXT, METH_ROLE_DECL,
                              METH_ROLE_DECL.replace("owl:ObjectProperty", "owl:DatatypeProperty"))},
         "spf:methodologyUsedByJobFunction as an owl:ObjectProperty"),
        ("schema roles link domain removed",
         {"schema_text": swap(SCHEMA_TEXT, METH_ROLE_DR,
                              "rdfs:range spf:JobFunction ;\n    owl:inverseOf spf:jobFunctionUsesMethodology .")},
         "spf:methodologyUsedByJobFunction must have rdfs:domain spf:Methodology"),
        ("schema roles link range removed",
         {"schema_text": swap(SCHEMA_TEXT, METH_ROLE_DR,
                              "rdfs:domain spf:Methodology ;\n    owl:inverseOf spf:jobFunctionUsesMethodology .")},
         "spf:methodologyUsedByJobFunction must have rdfs:range spf:JobFunction"),
        ("schema roles link inverse removed",
         {"schema_text": swap(SCHEMA_TEXT, METH_ROLE_DR,
                              "rdfs:domain spf:Methodology ; rdfs:range spf:JobFunction .")},
         "spf:methodologyUsedByJobFunction must declare owl:inverseOf"),
        ("all-tasks column removed", {"drop": "All Tasks Involving the Methodology"},
         "is missing consumed column"),
        ("blank all-tasks link",
         {"rows": [dict(meth_row("Scrum Method"), **{"All Tasks Involving the Methodology": ""}),
                   meth_row("Kanban Method", tasks="Beta")]}, "the owned tasks link"),
        ("task does not resolve to an activity",
         {"rows": [meth_row("Scrum Method", tasks="Nope"), meth_row("Kanban Method", tasks="Beta")]},
         "does not resolve to an Activity"),
        ("task listed more than once in one cell",
         {"rows": [meth_row("Scrum Method", tasks="Alpha,Alpha"), meth_row("Kanban Method", tasks="Beta")]},
         "listed more than once"),
        ("schema tasks link not an ObjectProperty",
         {"schema_text": swap(SCHEMA_TEXT, METH_LINK_DECL,
                              METH_LINK_DECL.replace("owl:ObjectProperty", "owl:DatatypeProperty"))},
         "as an owl:ObjectProperty"),
        ("schema tasks link domain removed",
         {"schema_text": swap(SCHEMA_TEXT, METH_LINK_DR,
                              "rdfs:range spf:Activity ;\n    owl:inverseOf spf:activityInvolvedInMethodology .")},
         "must have rdfs:domain spf:Methodology"),
        ("schema tasks link range removed",
         {"schema_text": swap(SCHEMA_TEXT, METH_LINK_DR,
                              "rdfs:domain spf:Methodology ;\n    owl:inverseOf spf:activityInvolvedInMethodology .")},
         "must have rdfs:range spf:Activity"),
        ("schema tasks link inverse removed",
         {"schema_text": swap(SCHEMA_TEXT, METH_LINK_DR,
                              "rdfs:domain spf:Methodology ; rdfs:range spf:Activity .")},
         "must declare owl:inverseOf"),
        ("schema lacks the class",
         {"schema_text": swap(SCHEMA_TEXT, "spf:Methodology a owl:Class",
                              "spf:Methodology a owl:Thing")},
         "as an owl:Class"),
        ("schema prose field not a DatatypeProperty",
         {"schema_text": swap(SCHEMA_TEXT, METH_PROSE_DECL,
                              METH_PROSE_DECL.replace("owl:DatatypeProperty", "owl:ObjectProperty"))},
         "spf:methodologyWhenUsed as an owl:DatatypeProperty"),
        ("schema prose field domain not the class",
         {"schema_text": swap(SCHEMA_TEXT, METH_DOMAIN,
                              METH_DOMAIN.replace(" ; rdfs:domain spf:Methodology", ""))},
         "must have rdfs:domain spf:Methodology"),
        ("schema with no spf prefix",
         {"schema_text": SCHEMA_TEXT.replace("@prefix spf:", "@prefix zzz:", 1)},
         "no '@prefix spf:' line found"),
        ("unparsable schema",
         {"schema_text": "@prefix spf: <https://x/ns#> .\nthis is not turtle\n"},
         "could not parse schema"),
        ("header-only file", {"rows": []}, "has no rows"),
        ("consumed column removed", {"drop": "Who Created This Method?"},
         "is missing consumed column"),
        ("Data Type not Methodology",
         {"rows": [dict(meth_row("Scrum Method"), **{"Data Type": "Workshop"}),
                   meth_row("Kanban Method")]}, "expected 'Methodology'"),
        ("blank required written field",
         {"rows": [dict(meth_row("Scrum Method"), **{"Steps to Perform the Method": ""}),
                   meth_row("Kanban Method")]}, "a required written field"),
        ("blank learn-more link",
         {"rows": [dict(meth_row("Scrum Method"), **{"Resource to Learn More": ""}),
                   meth_row("Kanban Method")]}, "the learn-more link"),
        ("malformed learn-more URL",
         {"rows": [dict(meth_row("Scrum Method"), **{"Resource to Learn More": "not a url"}),
                   meth_row("Kanban Method")]}, "not a well-formed http(s) URL"),
        ("name slugs to empty", {"rows": [meth_row("!!!"), meth_row("Kanban Method")]},
         "produces an empty slug"),
        ("two names collide to one slug",
         {"rows": [meth_row("Scrum Method!"), meth_row("Scrum Method?")]}, "collide to one slug"),
        ("row with data but a blank name",
         {"rows": [dict(meth_row("Scrum Method"), **{"Agile Method Name": ""}),
                   meth_row("Kanban Method")]}, "row has data but a blank"),
        ("undecodable file",
         {"raw": b"Agile Method Name\n\x81\x81 bad bytes\n"}, "could not decode"),
    ]:
        rc, msg, wrote = meth(tmp, **kw)
        must_fail(label, rc, msg, needle, wrote)

# =====================================================================
#  8. tools/build_milestone_instances.py
# =====================================================================
print("build_milestone_instances.py")

MILE_GEN = REPO / "tools" / "build_milestone_instances.py"
MILE_COLS = ["Milestone Name", "Data Type", "Where Can I Learn More?",
             "Milestone Description", "Why Is This Milestone Important?",
             "When Should You Do This Milestone In Projects?",
             "Milestone Order", "Should Be Done Before", "Should Be Done After"]
MILE_PROSE_DECL = ('spf:milestoneImportance a owl:DatatypeProperty ; '
                   'rdfs:label "milestone importance"')
MILE_DOMAIN = ('skos:definition "When to do this milestone in a project."@en ; '
               'rdfs:domain spf:Milestone .')
# The exact ordering-property declaration line and the precedes super-property
# declaration, for the ordering schema-shape mutations (swap guards drift).
MILE_ORDER_DECL = ("spf:milestonePrecedesMilestone   rdfs:subPropertyOf spf:precedes ; "
                   "rdfs:domain spf:Milestone ;   rdfs:range spf:Milestone ;")
MILE_PRECEDES_DECL = "spf:precedes a owl:ObjectProperty, owl:TransitiveProperty"


def mile_row(name="Intake", learn="Atlassian Agile Coach: https://www.atlassian.com/agile",
             order="1", before="", after=""):
    return {"Milestone Name": name, "Data Type": "Milestone",
            "Where Can I Learn More?": learn, "Milestone Description": "desc",
            "Why Is This Milestone Important?": "why",
            "When Should You Do This Milestone In Projects?": "when",
            "Milestone Order": order, "Should Be Done Before": before,
            "Should Be Done After": after}


def mile_base():
    # a valid two-milestone sequence: Intake (1) -> Scope (2)
    return [mile_row("Intake", order="1", before="Scope", after=""),
            mile_row("Scope", order="2", before="", after="Intake")]


def mile(tmp, rows=None, schema_text=None, drop=None, remove=None, raw=None):
    src = Path(tmp) / "src"
    shutil.rmtree(src, ignore_errors=True)
    src.mkdir()
    write_csv(src / "milestones.csv", [c for c in MILE_COLS if c != drop],
              mile_base() if rows is None else rows)
    if raw is not None:
        (src / "milestones.csv").write_bytes(raw)
    if remove:
        (src / remove).unlink()
    schema = SCHEMA
    if schema_text is not None:
        schema = Path(tmp) / "schema.ttl"
        schema.write_text(schema_text, encoding="utf-8")
    out = Path(tmp) / "out.ttl"
    out.unlink(missing_ok=True)
    rc, msg = run([MILE_GEN, "--src-dir", src, "--schema", schema, "--out", out])
    return rc, msg, out.exists()


with tempfile.TemporaryDirectory() as tmp:
    rc, msg, wrote = mile(tmp)
    check(rc == 0 and wrote, "CONTROL valid milestones -> exit 0 + file", msg)
    ctrl_out = (Path(tmp) / "out.ttl").read_text(encoding="utf-8") if wrote else ""
    check("spf:milestone-intake spf:milestonePrecedesMilestone spf:milestone-scope ." in ctrl_out,
          "CONTROL emits the milestonePrecedesMilestone edge", ctrl_out[-400:])
    for label, kw, needle in [
        ("source csv missing", {"remove": "milestones.csv"}, "input not found"),
        ("schema lacks the class",
         {"schema_text": swap(SCHEMA_TEXT, "spf:Milestone a owl:Class",
                              "spf:Milestone a owl:Thing")},
         "as an owl:Class"),
        ("schema prose field not a DatatypeProperty",
         {"schema_text": swap(SCHEMA_TEXT, MILE_PROSE_DECL,
                              MILE_PROSE_DECL.replace("owl:DatatypeProperty", "owl:ObjectProperty"))},
         "spf:milestoneImportance as an owl:DatatypeProperty"),
        ("schema prose field domain not the class",
         {"schema_text": swap(SCHEMA_TEXT, MILE_DOMAIN,
                              MILE_DOMAIN.replace(" ; rdfs:domain spf:Milestone", ""))},
         "must have rdfs:domain spf:Milestone"),
        ("schema with no spf prefix",
         {"schema_text": SCHEMA_TEXT.replace("@prefix spf:", "@prefix zzz:", 1)},
         "no '@prefix spf:' line found"),
        ("unparsable schema",
         {"schema_text": "@prefix spf: <https://x/ns#> .\nthis is not turtle\n"},
         "could not parse schema"),
        ("header-only file", {"rows": []}, "has no rows"),
        ("consumed column removed", {"drop": "Why Is This Milestone Important?"},
         "is missing consumed column"),
        ("Data Type not Milestone",
         {"rows": [dict(mile_row("Intake"), **{"Data Type": "Workshop"}),
                   mile_row("Scope")]}, "expected 'Milestone'"),
        ("blank required written field",
         {"rows": [dict(mile_row("Intake"), **{"Milestone Description": ""}),
                   mile_row("Scope")]}, "a required written field"),
        ("learn-more cell has no URL",
         {"rows": [dict(mile_row("Intake"), **{"Where Can I Learn More?": "no link here"}),
                   mile_row("Scope")]}, "has no http(s) URL"),
        ("one URL labelled two ways",
         {"rows": [mile_row("Intake", learn="Label One: https://ex.com/a"),
                   mile_row("Scope", learn="Label Two: https://ex.com/a")]},
         "labelled two ways"),
        ("name slugs to empty", {"rows": [mile_row("!!!"), mile_row("Scope")]},
         "produces an empty slug"),
        ("two names collide to one slug",
         {"rows": [mile_row("Intake!"), mile_row("Intake?")]}, "collide to one slug"),
        ("row with data but a blank name",
         {"rows": [dict(mile_row("Intake"), **{"Milestone Name": ""}), mile_row("Scope")]},
         "row has data but a blank"),
        ("undecodable file",
         {"raw": b"Milestone Name\n\x81\x81 bad bytes\n"}, "could not decode"),
        # --- ordering gates (0.18.0) ---
        ("ordering prop not a sub-property of precedes",
         {"schema_text": swap(SCHEMA_TEXT, MILE_ORDER_DECL,
                              MILE_ORDER_DECL.replace("rdfs:subPropertyOf spf:precedes",
                                                      "rdfs:subPropertyOf spf:comprises"))},
         "as rdfs:subPropertyOf spf:precedes"),
        ("precedes super-property not an ObjectProperty",
         {"schema_text": swap(SCHEMA_TEXT, MILE_PRECEDES_DECL,
                              "spf:precedes a owl:TransitiveProperty")},
         "spf:precedes as an owl:ObjectProperty"),
        ("ordering prop domain not the class",
         {"schema_text": swap(SCHEMA_TEXT, MILE_ORDER_DECL,
                              MILE_ORDER_DECL.replace(" rdfs:domain spf:Milestone ;", "", 1))},
         "spf:milestonePrecedesMilestone must have rdfs:domain spf:Milestone"),
        ("ordering prop range not the class",
         {"schema_text": swap(SCHEMA_TEXT, MILE_ORDER_DECL,
                              MILE_ORDER_DECL.replace("   rdfs:range spf:Milestone ;", "", 1))},
         "spf:milestonePrecedesMilestone must have rdfs:range spf:Milestone"),
        ("milestone order not an integer",
         {"rows": [mile_row("Intake", order="two", before="Scope", after=""),
                   mile_row("Scope", order="2", before="", after="Intake")]},
         "not a non-negative integer"),
        ("milestone order ranks tie",
         {"rows": [mile_row("Intake", order="1", before="Scope", after=""),
                   mile_row("Scope", order="1", before="", after="Intake")]},
         "not a clean 1..2 sequence"),
        ("milestone order ranks gap",
         {"rows": [mile_row("Intake", order="1", before="Scope", after=""),
                   mile_row("Scope", order="3", before="", after="Intake")]},
         "not a clean 1..2 sequence"),
        ("aggregate has a non-empty before/after",
         {"rows": [mile_row("Intake", order="1", before="Scope", after=""),
                   mile_row("Scope", order="2", before="", after="Intake"),
                   mile_row("All Milestones", order="0", before="Intake", after="")]},
         "must sit outside the sequence"),
        ("no sequenced milestones",
         {"rows": [mile_row("Intake", order="0", before="", after=""),
                   mile_row("Scope", order="0", before="", after="")]},
         "no sequenced milestones"),
        ("before/after names an unknown milestone",
         {"rows": [mile_row("Intake", order="1", before="Ghost", after=""),
                   mile_row("Scope", order="2", before="", after="Intake")]},
         "is not a known milestone"),
        ("'after' disagrees with the rank order",
         {"rows": [mile_row("Intake", order="1", before="Scope", after=""),
                   mile_row("Scope", order="2", before="Launch", after="Intake"),
                   mile_row("Launch", order="3", before="", after="Intake")]},
         "immediately before it"),
        ("'before' disagrees with the rank order",
         {"rows": [mile_row("Intake", order="1", before="Launch", after=""),
                   mile_row("Scope", order="2", before="Launch", after="Intake"),
                   mile_row("Launch", order="3", before="", after="Scope")]},
         "immediately after it"),
    ]:
        rc, msg, wrote = mile(tmp, **kw)
        must_fail(label, rc, msg, needle, wrote)


# =====================================================================
#  9. tools/build_projecttype_instances.py
# =====================================================================
print("build_projecttype_instances.py")

PT_GEN = REPO / "tools" / "build_projecttype_instances.py"
PT_COLS = ["Project Type", "Data Types", "Project Type Description"]


def pt_row(name="Website Project", dtype="Project Type", desc="a kind of project"):
    return {"Project Type": name, "Data Types": dtype,
            "Project Type Description": desc}


def pt_base():
    # the export labels only the first row's "Data Types"; the rest are blank.
    return [pt_row("Website Project", "Project Type", "desc one"),
            pt_row("Mobile App Project", "", "desc two")]


def pt(tmp, rows=None, schema_text=None, drop=None, remove=None, raw=None):
    src = Path(tmp) / "src"
    shutil.rmtree(src, ignore_errors=True)
    src.mkdir()
    write_csv(src / "export - Project Types.csv", [c for c in PT_COLS if c != drop],
              pt_base() if rows is None else rows)
    if raw is not None:
        (src / "export - Project Types.csv").write_bytes(raw)
    if remove:
        (src / remove).unlink()
    schema = SCHEMA
    if schema_text is not None:
        schema = Path(tmp) / "schema.ttl"
        schema.write_text(schema_text, encoding="utf-8")
    out = Path(tmp) / "out.ttl"
    out.unlink(missing_ok=True)
    rc, msg = run([PT_GEN, "--src-dir", src, "--schema", schema, "--out", out])
    return rc, msg, out.exists()


with tempfile.TemporaryDirectory() as tmp:
    rc, msg, wrote = pt(tmp)
    # the base has a blank "Data Types" on the second row; passing proves the
    # blank-is-accepted export quirk is handled.
    check(rc == 0 and wrote, "CONTROL valid project types (blank 2nd Data Types) -> exit 0 + file", msg)
    ctrl_out = (Path(tmp) / "out.ttl").read_text(encoding="utf-8") if wrote else ""
    check("spf:project-type-website-project a spf:ProjectType" in ctrl_out,
          "CONTROL emits a ProjectType individual", ctrl_out[-400:])
    for label, kw, needle in [
        ("source csv missing", {"remove": "export - Project Types.csv"}, "input not found"),
        ("schema lacks the class",
         {"schema_text": swap(SCHEMA_TEXT, "spf:ProjectType a owl:Class",
                              "spf:ProjectType a owl:Thing")},
         "as an owl:Class"),
        ("schema with no spf prefix",
         {"schema_text": SCHEMA_TEXT.replace("@prefix spf:", "@prefix zzz:", 1)},
         "no '@prefix spf:' line found"),
        ("unparsable schema",
         {"schema_text": "@prefix spf: <https://x/ns#> .\nthis is not turtle\n"},
         "could not parse schema"),
        ("header-only file", {"rows": []}, "has no rows"),
        ("consumed column removed", {"drop": "Project Type Description"},
         "is missing consumed column"),
        ("Data Types a foreign type",
         {"rows": [pt_row("Website Project", "Workshop", "d"),
                   pt_row("Mobile App Project", "", "d")]},
         "expected 'Project Type' or blank"),
        ("no row carries the expected Data Type",
         {"rows": [pt_row("Website Project", "", "d"),
                   pt_row("Mobile App Project", "", "d")]},
         "wrong source file?"),
        ("blank description",
         {"rows": [pt_row("Website Project", "Project Type", ""),
                   pt_row("Mobile App Project", "", "d")]},
         "a required written field"),
        ("name slugs to empty",
         {"rows": [pt_row("!!!", "Project Type", "d"), pt_row("Mobile App Project", "", "d")]},
         "produces an empty slug"),
        ("two names collide to one slug",
         {"rows": [pt_row("Website Project!", "Project Type", "d"),
                   pt_row("Website Project?", "", "d")]}, "collide to one slug"),
        ("row with data but a blank name",
         {"rows": [dict(pt_row("Website Project"), **{"Project Type": ""}),
                   pt_row("Mobile App Project", "", "d")]},
         "row has data but a blank"),
        ("undecodable file",
         {"raw": b"Project Type\n\x81\x81 bad bytes\n"}, "could not decode"),
    ]:
        rc, msg, wrote = pt(tmp, **kw)
        must_fail(label, rc, msg, needle, wrote)


# =====================================================================
#  10. tools/build_companytype_instances.py
#      Self-owned label + two OWNED context links (companyTypeKeyDeliverable ->
#      Deliverable, companyTypeWorksWithStakeholder -> Stakeholder, added 0.29.0),
#      each MIRROR-gated against its second source copy (deliverables.csv "Company
#      Type", stakeholders.csv "Relevant Company Types"). Killing tests prove the
#      schema shape checks, referential integrity, and both mirror gates fire.
# =====================================================================
print("build_companytype_instances.py")

CT_GEN = REPO / "tools" / "build_companytype_instances.py"
CT_COLS = ["Name", "Data Type",
           "Key Project Deliverables for This Environment", "Stakeholders"]
CT_DELIV_DECL = ('spf:companyTypeKeyDeliverable a owl:ObjectProperty ; '
                 'rdfs:label "key deliverable"')
CT_STAKE_RANGE = "rdfs:domain spf:CompanyType ; rdfs:range spf:Stakeholder"
# fixture sibling A-Box files: the valid Deliverable / Stakeholder link targets.
CT_DELIV_TTL = (P + "spf:deliverable-business-plan a spf:Deliverable .\n"
                    "spf:deliverable-project-hand-off a spf:Deliverable .\n")
CT_STAKE_TTL = (P + "spf:stakeholder-end-user a spf:Stakeholder .\n"
                    "spf:stakeholder-client a spf:Stakeholder .\n")


def ct_row(name="In-house Company", dtype="Company Type",
           delivs="Business Plan", stakes="End-user"):
    return {"Name": name, "Data Type": dtype,
            "Key Project Deliverables for This Environment": delivs,
            "Stakeholders": stakes}


def ct_base():
    return [ct_row("In-house Company", delivs="Business Plan", stakes="End-user"),
            ct_row("Agency", delivs="Project Hand-off", stakes="Client,End-user")]


def ct_deliv_base():
    # deliverables.csv mirror: agrees with ct_base's deliverable links exactly.
    return [{"Deliverable Name": "Business Plan", "Company Type": "In-house Company"},
            {"Deliverable Name": "Project Hand-off", "Company Type": "Agency"}]


def ct_stake_base():
    # stakeholders.csv mirror: agrees with ct_base's stakeholder links exactly.
    return [{"Name": "End-user", "Relevant Company Types": "In-house Company,Agency"},
            {"Name": "Client", "Relevant Company Types": "Agency"}]


def ct(tmp, rows=None, schema_text=None, drop=None, remove=None, raw=None,
       deliv_rows=None, stake_rows=None, deliv_ttl=None, stake_ttl=None,
       deliv_drop=None, stake_drop=None, rm_ttl=None):
    src = Path(tmp) / "src"
    shutil.rmtree(src, ignore_errors=True)
    src.mkdir()
    write_csv(src / "company_type.csv", [c for c in CT_COLS if c != drop],
              ct_base() if rows is None else rows)
    write_csv(src / "deliverables.csv",
              [c for c in ["Deliverable Name", "Company Type"] if c != deliv_drop],
              ct_deliv_base() if deliv_rows is None else deliv_rows)
    write_csv(src / "stakeholders.csv",
              [c for c in ["Name", "Relevant Company Types"] if c != stake_drop],
              ct_stake_base() if stake_rows is None else stake_rows)
    dttl = Path(tmp) / "deliverables.ttl"
    dttl.write_text(CT_DELIV_TTL if deliv_ttl is None else deliv_ttl, encoding="utf-8")
    sttl = Path(tmp) / "stakeholders.ttl"
    sttl.write_text(CT_STAKE_TTL if stake_ttl is None else stake_ttl, encoding="utf-8")
    if raw is not None:
        (src / "company_type.csv").write_bytes(raw)
    if remove:
        (src / remove).unlink()
    for n in (rm_ttl or []):
        (Path(tmp) / n).unlink()
    schema = SCHEMA
    if schema_text is not None:
        schema = Path(tmp) / "schema.ttl"
        schema.write_text(schema_text, encoding="utf-8")
    out = Path(tmp) / "out.ttl"
    out.unlink(missing_ok=True)
    rc, msg = run([CT_GEN, "--src-dir", src, "--schema", schema, "--out", out,
                   "--deliverables-ttl", dttl, "--stakeholders-ttl", sttl])
    return rc, msg, out.exists()


with tempfile.TemporaryDirectory() as tmp:
    rc, msg, wrote = ct(tmp)
    check(rc == 0 and wrote, "CONTROL valid company types -> exit 0 + file", msg)
    ctrl_out = (Path(tmp) / "out.ttl").read_text(encoding="utf-8") if wrote else ""
    check("spf:company-type-in-house-company a spf:CompanyType" in ctrl_out
          and "spf:companyTypeKeyDeliverable spf:deliverable-business-plan" in ctrl_out
          and "spf:companyTypeWorksWithStakeholder" in ctrl_out,
          "CONTROL emits a CompanyType with its owned deliverable + stakeholder links", ctrl_out[-500:])
    ctrl_body = "\n".join(l for l in ctrl_out.splitlines() if not l.lstrip().startswith("#"))
    check("rdfs:comment" not in ctrl_body,
          "CONTROL emits no rdfs:comment triple (source has no description)", ctrl_body[-400:])
    for label, kw, needle in [
        ("source csv missing", {"remove": "company_type.csv"}, "input not found"),
        ("deliverables.csv missing", {"remove": "deliverables.csv"}, "input not found"),
        ("stakeholders.csv missing", {"remove": "stakeholders.csv"}, "input not found"),
        ("deliverables.ttl missing", {"rm_ttl": ["deliverables.ttl"]}, "input not found"),
        ("stakeholders.ttl missing", {"rm_ttl": ["stakeholders.ttl"]}, "input not found"),
        ("schema lacks the class",
         {"schema_text": swap(SCHEMA_TEXT, "spf:CompanyType a owl:Class",
                              "spf:CompanyType a owl:Thing")},
         "as an owl:Class"),
        ("link property not an ObjectProperty",
         {"schema_text": swap(SCHEMA_TEXT, CT_DELIV_DECL,
                              CT_DELIV_DECL.replace("owl:ObjectProperty", "owl:DatatypeProperty"))},
         "as an owl:ObjectProperty"),
        ("link property range not the class",
         {"schema_text": swap(SCHEMA_TEXT, CT_STAKE_RANGE,
                              CT_STAKE_RANGE.replace("spf:Stakeholder", "spf:Thing"))},
         "must have rdfs:range spf:Stakeholder"),
        ("schema with no spf prefix",
         {"schema_text": SCHEMA_TEXT.replace("@prefix spf:", "@prefix zzz:", 1)},
         "no '@prefix spf:' line found"),
        ("unparsable schema",
         {"schema_text": "@prefix spf: <https://x/ns#> .\nthis is not turtle\n"},
         "could not parse schema"),
        ("header-only file", {"rows": []}, "has no rows"),
        ("consumed column removed", {"drop": "Stakeholders"},
         "is missing consumed column"),
        ("Data Type not Company Type",
         {"rows": [dict(ct_row("In-house Company"), **{"Data Type": "Workshop"})]},
         "expected 'Company Type'"),
        ("name slugs to empty",
         {"rows": [ct_row("!!!", delivs="Business Plan", stakes="End-user")]},
         "produces an empty slug"),
        ("two names collide to one slug",
         {"rows": [ct_row("Agency!", delivs="Project Hand-off", stakes="Client"),
                   ct_row("Agency?", delivs="Project Hand-off", stakes="Client")]},
         "collide to one slug"),
        ("row with data but a blank name",
         {"rows": [dict(ct_row("In-house Company"), **{"Name": ""})]},
         "row has data but a blank"),
        ("lists unknown deliverable",
         {"rows": [ct_row("In-house Company", delivs="Ghost Deliverable", stakes="End-user")]},
         "unknown deliverable"),
        ("lists unknown stakeholder",
         {"rows": [ct_row("In-house Company", delivs="Business Plan", stakes="Ghost")]},
         "unknown stakeholder"),
        ("deliverable mirror: pair only on company-type side",
         {"deliv_rows": [{"Deliverable Name": "Business Plan", "Company Type": "In-house Company"}]},
         "DELIVERABLE MIRROR mismatch"),
        ("deliverable mirror: pair only on deliverable side",
         {"deliv_rows": ct_deliv_base() + [{"Deliverable Name": "Business Plan", "Company Type": "Agency"}]},
         "DELIVERABLE MIRROR mismatch"),
        ("stakeholder mirror: pair only on company-type side",
         {"stake_rows": [{"Name": "End-user", "Relevant Company Types": "In-house Company,Agency"}]},
         "STAKEHOLDER MIRROR mismatch"),
        ("stakeholder mirror: pair only on stakeholder side",
         {"stake_rows": [{"Name": "End-user", "Relevant Company Types": "In-house Company,Agency"},
                         {"Name": "Client", "Relevant Company Types": "In-house Company,Agency"}]},
         "STAKEHOLDER MIRROR mismatch"),
        ("deliverables.csv names unknown company type",
         {"deliv_rows": ct_deliv_base() + [{"Deliverable Name": "Business Plan", "Company Type": "Zzz Corp"}]},
         "names unknown company type"),
        ("deliverable mirror column missing", {"deliv_drop": "Company Type"},
         "missing the mirror column"),
        ("stakeholder mirror column missing", {"stake_drop": "Relevant Company Types"},
         "missing the mirror column"),
        ("deliverables.ttl types no Deliverable", {"deliv_ttl": P},
         "no spf:Deliverable individuals"),
        ("deliverables.ttl unparsable", {"deliv_ttl": P + "this is not turtle\n"},
         "could not parse"),
        ("stakeholders.ttl types no Stakeholder", {"stake_ttl": P},
         "no spf:Stakeholder individuals"),
        ("undecodable file",
         {"raw": b"Name\n\x81\x81 bad bytes\n"}, "could not decode"),
    ]:
        rc, msg, wrote = ct(tmp, **kw)
        must_fail(label, rc, msg, needle, wrote)


# =====================================================================
#  11. tools/build_jobindustry_instances.py
# =====================================================================
print("build_jobindustry_instances.py")

JI_GEN = REPO / "tools" / "build_jobindustry_instances.py"
JI_COLS = ["Job Industry Name", "Data Type", "Common Job Titles Within This Industry"]
JI_PROSE_DECL = ('spf:industryCommonJobTitles a owl:DatatypeProperty ; '
                 'rdfs:label "industry common job titles"')
JI_DOMAIN = ('skos:definition "The job titles commonly found in this industry, as a prose list."@en ;\n'
             '    rdfs:domain spf:JobIndustry .')


def ji_row(name="Academia", dtype="Job Industry", titles="1. Professor"):
    return {"Job Industry Name": name, "Data Type": dtype,
            "Common Job Titles Within This Industry": titles}


def ji_base():
    return [ji_row("Academia"), ji_row("Finance")]


def ji(tmp, rows=None, schema_text=None, drop=None, remove=None, raw=None):
    src = Path(tmp) / "src"
    shutil.rmtree(src, ignore_errors=True)
    src.mkdir()
    write_csv(src / "job_industry.csv", [c for c in JI_COLS if c != drop],
              ji_base() if rows is None else rows)
    if raw is not None:
        (src / "job_industry.csv").write_bytes(raw)
    if remove:
        (src / remove).unlink()
    schema = SCHEMA
    if schema_text is not None:
        schema = Path(tmp) / "schema.ttl"
        schema.write_text(schema_text, encoding="utf-8")
    out = Path(tmp) / "out.ttl"
    out.unlink(missing_ok=True)
    rc, msg = run([JI_GEN, "--src-dir", src, "--schema", schema, "--out", out])
    return rc, msg, out.exists()


with tempfile.TemporaryDirectory() as tmp:
    rc, msg, wrote = ji(tmp)
    check(rc == 0 and wrote, "CONTROL valid job industries -> exit 0 + file", msg)
    ctrl_out = (Path(tmp) / "out.ttl").read_text(encoding="utf-8") if wrote else ""
    check("spf:job-industry-academia a spf:JobIndustry" in ctrl_out
          and "spf:industryCommonJobTitles" in ctrl_out,
          "CONTROL emits a JobIndustry individual with its job titles", ctrl_out[-400:])
    for label, kw, needle in [
        ("source csv missing", {"remove": "job_industry.csv"}, "input not found"),
        ("schema lacks the class",
         {"schema_text": swap(SCHEMA_TEXT, "spf:JobIndustry a owl:Class",
                              "spf:JobIndustry a owl:Thing")},
         "as an owl:Class"),
        ("schema prose field not a DatatypeProperty",
         {"schema_text": swap(SCHEMA_TEXT, JI_PROSE_DECL,
                              JI_PROSE_DECL.replace("owl:DatatypeProperty", "owl:ObjectProperty"))},
         "spf:industryCommonJobTitles as an owl:DatatypeProperty"),
        ("schema prose field domain not the class",
         {"schema_text": swap(SCHEMA_TEXT, JI_DOMAIN,
                              JI_DOMAIN.replace(" ;\n    rdfs:domain spf:JobIndustry", ""))},
         "must have rdfs:domain spf:JobIndustry"),
        ("schema with no spf prefix",
         {"schema_text": SCHEMA_TEXT.replace("@prefix spf:", "@prefix zzz:", 1)},
         "no '@prefix spf:' line found"),
        ("unparsable schema",
         {"schema_text": "@prefix spf: <https://x/ns#> .\nthis is not turtle\n"},
         "could not parse schema"),
        ("header-only file", {"rows": []}, "has no rows"),
        ("consumed column removed", {"drop": "Common Job Titles Within This Industry"},
         "is missing consumed column"),
        ("Data Type not Job Industry",
         {"rows": [dict(ji_row("Academia"), **{"Data Type": "Workshop"}),
                   ji_row("Finance")]}, "expected 'Job Industry'"),
        ("blank written field",
         {"rows": [dict(ji_row("Academia"), **{"Common Job Titles Within This Industry": ""}),
                   ji_row("Finance")]}, "a required written field"),
        ("name slugs to empty", {"rows": [ji_row("!!!"), ji_row("Finance")]},
         "produces an empty slug"),
        ("two names collide to one slug",
         {"rows": [ji_row("Finance!"), ji_row("Finance?")]}, "collide to one slug"),
        ("row with data but a blank name",
         {"rows": [dict(ji_row("Academia"), **{"Job Industry Name": ""}), ji_row("Finance")]},
         "row has data but a blank"),
        ("undecodable file",
         {"raw": b"Job Industry Name\n\x81\x81 bad bytes\n"}, "could not decode"),
    ]:
        rc, msg, wrote = ji(tmp, **kw)
        must_fail(label, rc, msg, needle, wrote)

# =====================================================================
#  12. tools/build_deliverable_instances.py
#      Focus: the owned deliverable -> milestone cross-class link and its
#      MILESTONE MIRROR gate (the new fail-closed checks added with it). The
#      generator's older activity-mirror / derivation gates are exercised by the
#      CONTROL path here; their own planted-violation cases are a separate backlog.
# =====================================================================
print("build_deliverable_instances.py")

DELIV_GEN = REPO / "tools" / "build_deliverable_instances.py"
DELIV_BASE = {
    "Deliverable Name": "Test Deliverable",
    "Deliverable Description": "d",
    "Why Is This Deliverable Important?": "i",
    "How Does This Deliverable Relate to Other Deliverables?": "r",
    "Where Can I Learn More?": "ref https://example.com/x",
    "Required Activities": "Alpha",
    "Required Skills for the Deliverable": "One",
    "Required Practices for the Deliverable": "P",
    "Project Milestone Where It's Delivered": "M One",
}
DELIV_COLS = list(DELIV_BASE)
DELIV_TTL = {
    "activities.ttl": P + "spf:activity-alpha a spf:Activity ; "
                          "spf:activityRequiresSkill spf:skill-one ; "
                          "spf:activityInvolvesPractice spf:practice-p .\n",
    "skills.ttl": P + "spf:skill-one a spf:Skill .\n",
    "practices.ttl": P + "spf:practice-p a spf:Practice .\n",
    "milestones.ttl": P + "spf:milestone-m-one a spf:Milestone .\n",
}
MILE_REV = [{"Milestone Name": "M One", "All Deliverables In the Milestone": "Test Deliverable"}]


def deliverable(tmp, rows=None, drop=None, ttl=None, mile_rows=None, remove=None,
                schema_text=None, **over):
    d = Path(tmp)
    for n, t in dict(DELIV_TTL, **(ttl or {})).items():
        (d / n).write_text(t, encoding="utf-8")
    if rows is None:
        rows = [dict(DELIV_BASE, **over)]
    write_csv(d / "deliverables.csv", [c for c in DELIV_COLS if c != drop], rows)
    write_csv(d / "activities.csv", ["Activity Name", "Associated Deliverables"],
              [{"Activity Name": "Alpha", "Associated Deliverables": "Test Deliverable"}])
    write_csv(d / "milestones.csv", ["Milestone Name", "All Deliverables In the Milestone"],
              MILE_REV if mile_rows is None else mile_rows)
    if remove:
        (d / remove).unlink()
    schema = SCHEMA
    if schema_text is not None:
        schema = d / "schema.ttl"
        schema.write_text(schema_text, encoding="utf-8")
    out = d / "out.ttl"
    out.unlink(missing_ok=True)
    rc, msg = run([DELIV_GEN, "--deliverables-csv", d / "deliverables.csv",
                   "--activities-csv", d / "activities.csv", "--activities-ttl", d / "activities.ttl",
                   "--skills-ttl", d / "skills.ttl", "--practices-ttl", d / "practices.ttl",
                   "--milestones-csv", d / "milestones.csv", "--milestones-ttl", d / "milestones.ttl",
                   "--schema", schema, "--out", out])
    return rc, msg, out.exists()


with tempfile.TemporaryDirectory() as tmp:
    rc, msg, wrote = deliverable(tmp)
    check(rc == 0 and wrote, "CONTROL valid deliverable -> exit 0 + file", msg)
    ctrl = (Path(tmp) / "out.ttl").read_text(encoding="utf-8") if wrote else ""
    check("spf:deliverable-test-deliverable a spf:Deliverable" in ctrl
          and "spf:deliverableMarksMilestone spf:milestone-m-one" in ctrl,
          "CONTROL emits a Deliverable with its owned milestone link", ctrl[-400:])
    for label, kw, needle in [
        ("marks unknown milestone", {"Project Milestone Where It's Delivered": "Nope"},
         "unknown milestone"),
        ("empty milestone cell", {"Project Milestone Where It's Delivered": ""},
         "no Project Milestone Where It's Delivered"),
        ("milestone mirror: pair only on deliverable side",
         {"mile_rows": [{"Milestone Name": "M One", "All Deliverables In the Milestone": ""}]},
         "MILESTONE MIRROR mismatch"),
        ("milestone mirror: pair only on milestone side",
         {"mile_rows": [{"Milestone Name": "M One",
                         "All Deliverables In the Milestone": "Test Deliverable, Ghost Deliverable"}]},
         "MILESTONE MIRROR mismatch"),
        ("milestones.ttl types no Milestone", {"ttl": {"milestones.ttl": P}},
         "no spf:Milestone individuals"),
        ("milestones.csv missing", {"remove": "milestones.csv"}, "input not found"),
        ("milestones.ttl missing", {"remove": "milestones.ttl"}, "input not found"),
    ]:
        rc, msg, wrote = deliverable(tmp, **kw)
        must_fail(label, rc, msg, needle, wrote)

# =====================================================================
#  13. tools/build_activity_instances.py
#      Focus: the owned activity -> milestone and activity -> tool cross-class links
#      and their DRIFT gates (each column vs the target side's independent copy —
#      milestone."Activities" / tool."Common Tasks Using the Tool" — reconciled to agree
#      EXACTLY, so any disagreement fails the build). The activity -> tool link is
#      inverse-once (spf:toolUsedBy is not stored). A blank
#      "Milestones" or tools cell is legitimate, so that is asserted too. The generator's
#      older skill/practice referential checks are exercised by the CONTROL path;
#      their own planted-violation cases are a separate backlog.
# =====================================================================
print("build_activity_instances.py")

ACT_GEN = REPO / "tools" / "build_activity_instances.py"
ACT_BASE = {
    "Activity Name": "Test Activity",
    "Activity Description": "d",
    "Why Is This Activity Important?": "i",
    "How Does the Activity Relate to Milestones and Deliverables and Workshops?": "r",
    "How To Complete the Activity": "h",
    "Where Can I Learn More?": "ref https://example.com/x",
    "Required Hard Skills": "One",
    "Practices": "P",
    "Milestones": "M One",
    "Possible Tech Fleet Tools to Perform the Activity": "T One",
}
ACT_COLS = list(ACT_BASE)
ACT_TTL = {
    "skills.ttl": P + "spf:skill-one a spf:Skill .\n",
    "practices.ttl": P + "spf:practice-p a spf:Practice .\n",
    "milestones.ttl": P + "spf:milestone-m-one a spf:Milestone .\n",
    "tools.ttl": P + "spf:tool-t-one a spf:Tool .\n",
}
ACT_MILE_REV = [{"Milestone Name": "M One", "Activities": "Test Activity"}]
ACT_TOOL_REV = [{"Tool Name": "T One", "Common Tasks Using the Tool": "Test Activity"}]


def activity(tmp, rows=None, drop=None, ttl=None, mile_rows=None, tool_rows=None,
             remove=None, schema_text=None, **over):
    d = Path(tmp)
    for n, t in dict(ACT_TTL, **(ttl or {})).items():
        (d / n).write_text(t, encoding="utf-8")
    if rows is None:
        rows = [dict(ACT_BASE, **over)]
    write_csv(d / "activities.csv", [c for c in ACT_COLS if c != drop], rows)
    write_csv(d / "milestones.csv", ["Milestone Name", "Activities"],
              ACT_MILE_REV if mile_rows is None else mile_rows)
    write_csv(d / "tools.csv", ["Tool Name", "Common Tasks Using the Tool"],
              ACT_TOOL_REV if tool_rows is None else tool_rows)
    if remove:
        (d / remove).unlink()
    schema = SCHEMA
    if schema_text is not None:
        schema = d / "schema.ttl"
        schema.write_text(schema_text, encoding="utf-8")
    out = d / "out.ttl"
    out.unlink(missing_ok=True)
    rc, msg = run([ACT_GEN, "--activities-csv", d / "activities.csv",
                   "--skills-ttl", d / "skills.ttl", "--practices-ttl", d / "practices.ttl",
                   "--milestones-ttl", d / "milestones.ttl", "--milestones-csv", d / "milestones.csv",
                   "--tools-ttl", d / "tools.ttl", "--tools-csv", d / "tools.csv",
                   "--schema", schema, "--out", out])
    return rc, msg, out.exists()


with tempfile.TemporaryDirectory() as tmp:
    rc, msg, wrote = activity(tmp)
    check(rc == 0 and wrote, "CONTROL valid activity -> exit 0 + file", msg)
    ctrl = (Path(tmp) / "out.ttl").read_text(encoding="utf-8") if wrote else ""
    check("spf:activity-test-activity a spf:Activity" in ctrl
          and "spf:activityReachesMilestone spf:milestone-m-one" in ctrl,
          "CONTROL emits an Activity with its owned milestone link", ctrl[-400:])
    # the owned activity -> tool link is emitted; the inverse (toolUsedBy) is NOT stored.
    check("spf:activityUsesTool spf:tool-t-one" in ctrl and "spf:toolUsedBy" not in ctrl,
          "CONTROL emits the owned activity -> tool link, inverse not stored", ctrl[-400:])
    # A blank "Milestones" cell is legitimate (an activity may reach no milestone):
    # exit 0, and no reaches link is emitted. Milestone side cleared so no drift.
    rc, msg, wrote = activity(tmp, Milestones="",
                              mile_rows=[{"Milestone Name": "M One", "Activities": ""}])
    blank = (Path(tmp) / "out.ttl").read_text(encoding="utf-8") if wrote else "activityReachesMilestone"
    check(rc == 0 and wrote and "spf:activityReachesMilestone" not in blank,
          "blank Milestones allowed -> exit 0, no reaches link", msg)
    # A blank tools cell is likewise legitimate: exit 0, no uses-tool link, no drift.
    rc, msg, wrote = activity(tmp, **{"Possible Tech Fleet Tools to Perform the Activity": ""},
                              tool_rows=[{"Tool Name": "T One", "Common Tasks Using the Tool": ""}])
    btool = (Path(tmp) / "out.ttl").read_text(encoding="utf-8") if wrote else "activityUsesTool"
    check(rc == 0 and wrote and "spf:activityUsesTool" not in btool,
          "blank tools allowed -> exit 0, no uses-tool link", msg)
    for label, kw, needle in [
        ("reaches unknown milestone", {"Milestones": "Nope"}, "unknown milestone"),
        ("any activity<->milestone drift fails (no allowlist)",
         {"mile_rows": [{"Milestone Name": "M One",
                         "Activities": "Test Activity, Ghost Activity"}]},
         "activity<->milestone DRIFT"),
        ("milestones.ttl types no Milestone", {"ttl": {"milestones.ttl": P}},
         "no spf:Milestone individuals"),
        ("milestones.csv missing", {"remove": "milestones.csv"}, "input not found"),
        ("milestones.ttl missing", {"remove": "milestones.ttl"}, "input not found"),
        ("uses unknown tool",
         {"Possible Tech Fleet Tools to Perform the Activity": "Nope"}, "unknown tool"),
        ("any activity<->tool drift fails (no allowlist)",
         {"tool_rows": [{"Tool Name": "T One",
                         "Common Tasks Using the Tool": "Test Activity, Ghost Activity"}]},
         "activity<->tool DRIFT"),
        ("tools.ttl types no Tool", {"ttl": {"tools.ttl": P}}, "no spf:Tool individuals"),
        ("tools.csv missing", {"remove": "tools.csv"}, "input not found"),
        ("tools.ttl missing", {"remove": "tools.ttl"}, "input not found"),
    ]:
        rc, msg, wrote = activity(tmp, **kw)
        must_fail(label, rc, msg, needle, wrote)

# =====================================================================
#  14. tools/build_jobspecialization_instances.py
#      Self-owned facts: label (required), description (OPTIONAL -> rdfs:comment),
#      tech job category (OPTIONAL, multi-valued -> split on comma). Plus TWO owned
#      cross-class links, each mirror-gated against the target's own column:
#      spf:specializationFocusesOnActivity (-> Activity, 0.32.0) from "Specialization
#      Tasks" vs activities."Associated Job Specializations"; and
#      spf:specializationInvolvedInProjectType (-> ProjectType, 0.33.0) from "Project
#      Types" vs project_types."Key Specializations Involved". Controls prove the
#      optional/multi behaviour and both links; killing tests prove every fail-closed
#      guard, the referential check, and both mirror directions on each link.
# =====================================================================
print("build_jobspecialization_instances.py")

JS_GEN = REPO / "tools" / "build_jobspecialization_instances.py"
JS_COLS = ["Specialization Name", "Data Type",
           "What Makes This Specialization Unique?", "Tech Job Category",
           "Specialization Tasks", "Project Types"]
JS_PROSE_DECL = ('spf:specializationTechJobCategory a owl:DatatypeProperty ; '
                 'rdfs:label "specialization tech job category"')
JS_DOMAIN = ('skos:definition "The broad tech job category a specialization sits in, '
             'as a short label; a specialization that spans two categories carries two values."@en ;\n'
             '    rdfs:domain spf:JobSpecialization .')
# the new specialization -> activity object property declaration (for schema-shape tests)
JS_ACT_DECL = ('spf:specializationFocusesOnActivity a owl:ObjectProperty ; '
               'rdfs:label "specialization focuses on activity"@en')
# the new specialization -> project type object property declaration
JS_PT_DECL = ('spf:specializationInvolvedInProjectType a owl:ObjectProperty ; '
              'rdfs:label "specialization involved in project type"@en')
# fixture sibling A-Boxes: the valid link targets, and the mirror CSVs. Each base
# specialization is mapped to a task and a project type so both mirrors agree.
JS_ACT_TTL = (P + "spf:activity-user-research a spf:Activity .\n"
                  "spf:activity-wireframing a spf:Activity .\n")
JS_PT_TTL = (P + "spf:project-type-website-project a spf:ProjectType .\n"
                 "spf:project-type-mobile-app-project a spf:ProjectType .\n")
JS_ACT_MIRROR = [{"Activity Name": "User Research",
                  "Associated Job Specializations": "Qualitative UX Research"},
                 {"Activity Name": "Wireframing",
                  "Associated Job Specializations": "Interaction Design"}]
JS_PT_MIRROR = [{"Project Type": "Website Project",
                 "Key Specializations Involved": "Qualitative UX Research"},
                {"Project Type": "Mobile App Project",
                 "Key Specializations Involved": "Interaction Design"}]
JS_ACT_COLS = ["Activity Name", "Associated Job Specializations"]
JS_PT_COLS = ["Project Type", "Key Specializations Involved"]
# name-keyed defaults so js_row("<base name>") always matches BOTH mirrors.
_JS_TASKS = {"Qualitative UX Research": "User Research", "Interaction Design": "Wireframing"}
_JS_PTYPES = {"Qualitative UX Research": "Website Project", "Interaction Design": "Mobile App Project"}


def js_row(name="Qualitative UX Research", dtype="Job Specialization",
           desc="what makes it unique", cat="User Experience", tasks=None, ptypes=None):
    return {"Specialization Name": name, "Data Type": dtype,
            "What Makes This Specialization Unique?": desc, "Tech Job Category": cat,
            "Specialization Tasks": _JS_TASKS.get(name, "User Research") if tasks is None else tasks,
            "Project Types": _JS_PTYPES.get(name, "Website Project") if ptypes is None else ptypes}


def js_base():
    return [js_row("Qualitative UX Research"), js_row("Interaction Design")]


def js(tmp, rows=None, schema_text=None, drop=None, remove=None, raw=None,
       act_rows=None, act_drop=None, ttl=None,
       pt_rows=None, pt_drop=None, pt_ttl=None):
    src = Path(tmp) / "src"
    shutil.rmtree(src, ignore_errors=True)
    src.mkdir()
    write_csv(src / "job_specializations.csv", [c for c in JS_COLS if c != drop],
              js_base() if rows is None else rows)
    write_csv(src / "activities.csv", [c for c in JS_ACT_COLS if c != act_drop],
              JS_ACT_MIRROR if act_rows is None else act_rows)
    write_csv(src / "export - Project Types.csv", [c for c in JS_PT_COLS if c != pt_drop],
              JS_PT_MIRROR if pt_rows is None else pt_rows)
    (src / "activities.ttl").write_text(JS_ACT_TTL if ttl is None else ttl, encoding="utf-8")
    (src / "project-types.ttl").write_text(JS_PT_TTL if pt_ttl is None else pt_ttl, encoding="utf-8")
    if raw is not None:
        (src / "job_specializations.csv").write_bytes(raw)
    if remove:
        (src / remove).unlink()
    schema = SCHEMA
    if schema_text is not None:
        schema = Path(tmp) / "schema.ttl"
        schema.write_text(schema_text, encoding="utf-8")
    out = Path(tmp) / "out.ttl"
    out.unlink(missing_ok=True)
    rc, msg = run([JS_GEN, "--src-dir", src, "--schema", schema, "--out", out,
                   "--activities-ttl", src / "activities.ttl",
                   "--project-types-ttl", src / "project-types.ttl"])
    return rc, msg, out.exists()


with tempfile.TemporaryDirectory() as tmp:
    rc, msg, wrote = js(tmp)
    check(rc == 0 and wrote, "CONTROL valid job specializations -> exit 0 + file", msg)
    # Read the DATA BODY only (the generated header comment names these predicates,
    # so a whole-file substring check would false-match the banner, not the triples).
    def body_of(path):
        text = Path(path).read_text(encoding="utf-8")
        return "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith("#"))

    ctrl_body = body_of(Path(tmp) / "out.ttl") if wrote else ""
    check("spf:job-specialization-qualitative-ux-research a spf:JobSpecialization" in ctrl_body
          and 'rdfs:comment' in ctrl_body
          and 'spf:specializationTechJobCategory "User Experience"@en' in ctrl_body,
          "CONTROL emits a JobSpecialization with label, comment, category", ctrl_body[-400:])
    check("spf:specializationFocusesOnActivity spf:activity-user-research" in ctrl_body,
          "CONTROL emits the owned specialization -> activity link", ctrl_body[-400:])
    check("spf:specializationInvolvedInProjectType spf:project-type-website-project" in ctrl_body,
          "CONTROL emits the owned specialization -> project type link", ctrl_body[-400:])

    # OPTIONAL description: blank is legitimate -> exit 0, no rdfs:comment emitted.
    # (Interaction Design keeps its mirror-matching task, so the activity mirror holds.)
    rc, msg, wrote = js(tmp, rows=[js_row("Qualitative UX Research", desc=""),
                                   js_row("Interaction Design", desc="", tasks="Wireframing")])
    blank_desc = body_of(Path(tmp) / "out.ttl") if wrote else "rdfs:comment"
    check(rc == 0 and wrote and "rdfs:comment" not in blank_desc
          and "spf:job-specialization-qualitative-ux-research" in blank_desc,
          "blank unique-description -> exit 0, no rdfs:comment emitted", msg)

    # OPTIONAL category: blank is legitimate -> exit 0, no category triple
    rc, msg, wrote = js(tmp, rows=[js_row("Qualitative UX Research", cat=""),
                                   js_row("Interaction Design", cat="", tasks="Wireframing")])
    blank_cat = body_of(Path(tmp) / "out.ttl") if wrote else "specializationTechJobCategory"
    check(rc == 0 and wrote and "specializationTechJobCategory" not in blank_cat,
          "blank tech job category -> exit 0, no category triple emitted", msg)

    # multi-valued category: a comma-joined cell is split into two values
    rc, msg, wrote = js(tmp, rows=[js_row("Qualitative UX Research", cat="Operations, Product Management"),
                                   js_row("Interaction Design", tasks="Wireframing")])
    multi = (Path(tmp) / "out.ttl").read_text(encoding="utf-8") if wrote else ""
    check(rc == 0 and wrote
          and 'spf:specializationTechJobCategory "Operations"@en , "Product Management"@en' in multi,
          "multi-valued category split on comma into two values", multi[-400:])

    for label, kw, needle in [
        ("source csv missing", {"remove": "job_specializations.csv"}, "input not found"),
        ("schema lacks the class",
         {"schema_text": swap(SCHEMA_TEXT, "spf:JobSpecialization a owl:Class",
                              "spf:JobSpecialization a owl:Thing")},
         "as an owl:Class"),
        ("schema category field not a DatatypeProperty",
         {"schema_text": swap(SCHEMA_TEXT, JS_PROSE_DECL,
                              JS_PROSE_DECL.replace("owl:DatatypeProperty", "owl:ObjectProperty"))},
         "spf:specializationTechJobCategory as an owl:DatatypeProperty"),
        ("schema category field domain not the class",
         {"schema_text": swap(SCHEMA_TEXT, JS_DOMAIN,
                              JS_DOMAIN.replace(" ;\n    rdfs:domain spf:JobSpecialization", ""))},
         "must have rdfs:domain spf:JobSpecialization"),
        ("schema with no spf prefix",
         {"schema_text": SCHEMA_TEXT.replace("@prefix spf:", "@prefix zzz:", 1)},
         "no '@prefix spf:' line found"),
        ("unparsable schema",
         {"schema_text": "@prefix spf: <https://x/ns#> .\nthis is not turtle\n"},
         "could not parse schema"),
        ("header-only file", {"rows": []}, "has no rows"),
        ("consumed column removed", {"drop": "Tech Job Category"},
         "is missing consumed column"),
        ("Data Type not Job Specialization",
         {"rows": [dict(js_row("Qualitative UX Research"), **{"Data Type": "Workshop"}),
                   js_row("Interaction Design")]}, "expected 'Job Specialization'"),
        ("name slugs to empty", {"rows": [js_row("!!!"), js_row("Interaction Design")]},
         "produces an empty slug"),
        ("two names collide to one slug",
         {"rows": [js_row("UX!"), js_row("UX?")]}, "collide to one slug"),
        ("row with data but a blank name",
         {"rows": [dict(js_row("Qualitative UX Research"), **{"Specialization Name": ""}),
                   js_row("Interaction Design")]}, "row has data but a blank"),
        ("undecodable file",
         {"raw": b"Specialization Name\n\x81\x81 bad bytes\n"}, "could not decode"),
        # --- the owned specialization -> activity link (0.32.0) ---
        ("schema activity link not an object property",
         {"schema_text": swap(SCHEMA_TEXT, JS_ACT_DECL,
                              JS_ACT_DECL.replace("owl:ObjectProperty", "owl:DatatypeProperty"))},
         "spf:specializationFocusesOnActivity as an owl:ObjectProperty"),
        ("lists an unknown activity",
         {"rows": [js_row("Qualitative UX Research", tasks="Ghost Activity"),
                   js_row("Interaction Design", tasks="Wireframing")]},
         "unknown activity"),
        ("activities.ttl types no Activity", {"ttl": P}, "no spf:Activity individuals"),
        ("activities.ttl missing", {"remove": "activities.ttl"}, "input not found"),
        ("activity mirror column missing", {"act_drop": "Associated Job Specializations"},
         "missing the mirror column"),
        ("activity mirror: pair only on specialization side",
         {"act_rows": [{"Activity Name": "User Research",
                        "Associated Job Specializations": "Qualitative UX Research"}]},
         "ACTIVITY MIRROR mismatch"),
        ("activity mirror: pair only on activity side",
         {"act_rows": [{"Activity Name": "User Research",
                        "Associated Job Specializations": "Qualitative UX Research"},
                       {"Activity Name": "Wireframing",
                        "Associated Job Specializations": "Interaction Design, Qualitative UX Research"}]},
         "ACTIVITY MIRROR mismatch"),
        ("activity mirror names an unknown specialization",
         {"act_rows": [{"Activity Name": "User Research",
                        "Associated Job Specializations": "Qualitative UX Research"},
                       {"Activity Name": "Wireframing",
                        "Associated Job Specializations": "Ghost Specialization"}]},
         "names unknown specialization"),
        # --- the owned specialization -> project type link (0.33.0) ---
        ("schema project-type link not an object property",
         {"schema_text": swap(SCHEMA_TEXT, JS_PT_DECL,
                              JS_PT_DECL.replace("owl:ObjectProperty", "owl:DatatypeProperty"))},
         "spf:specializationInvolvedInProjectType as an owl:ObjectProperty"),
        ("lists an unknown project type",
         {"rows": [js_row("Qualitative UX Research", ptypes="Ghost Project"),
                   js_row("Interaction Design")]},
         "unknown project type"),
        ("project-types.ttl types no ProjectType", {"pt_ttl": P},
         "no spf:ProjectType individuals"),
        ("project-types.ttl missing", {"remove": "project-types.ttl"}, "input not found"),
        ("project-type mirror column missing", {"pt_drop": "Key Specializations Involved"},
         "missing the mirror column"),
        ("project-type mirror: pair only on specialization side",
         {"pt_rows": [{"Project Type": "Website Project",
                       "Key Specializations Involved": "Qualitative UX Research"}]},
         "PROJECT TYPE MIRROR mismatch"),
        ("project-type mirror: pair only on project-type side",
         {"pt_rows": [{"Project Type": "Website Project",
                       "Key Specializations Involved": "Qualitative UX Research"},
                      {"Project Type": "Mobile App Project",
                       "Key Specializations Involved": "Interaction Design, Qualitative UX Research"}]},
         "PROJECT TYPE MIRROR mismatch"),
        ("project-type mirror names an unknown specialization",
         {"pt_rows": [{"Project Type": "Website Project",
                       "Key Specializations Involved": "Qualitative UX Research"},
                      {"Project Type": "Mobile App Project",
                       "Key Specializations Involved": "Ghost Specialization"}]},
         "names unknown specialization"),
    ]:
        rc, msg, wrote = js(tmp, **kw)
        must_fail(label, rc, msg, needle, wrote)

# =====================================================================
#  15. tools/build_stakeholder_instances.py
#      Self-owned facts: label (required), description (OPTIONAL -> rdfs:comment;
#      blank for all 5 real rows today). No "Data Type" column in this source, so
#      file identity is guarded by requiring the stakeholder-specific "Stakeholder
#      Description" column (the consumed-column test proves that guard fires). Plus
#      two owned cross-class links (0.30.0): the deliverable link REUSES the serves
#      family (spf:deliverableServesStakeholder, stored deliverable->stakeholder,
#      single-source) and the workshop link is new (spf:stakeholderParticipatesIn-
#      Workshop, stakeholder->workshop) and mirror-gated against workshops."Who Takes
#      Part". Killing tests prove every fail-closed guard, both mirror directions,
#      and the inner-CSV cell split for a comma-bearing workshop name.
# =====================================================================
print("build_stakeholder_instances.py")

SH_GEN = REPO / "tools" / "build_stakeholder_instances.py"
SH_COLS = ["Name", "Stakeholder Description", "Deliverables", "Workshops"]
# fixture sibling A-Box files: the valid Deliverable / Workshop link targets.
# "Demo, Deck Workshop" carries a comma, so in the source list it is quoted; it
# proves the generator's inner-CSV cell split, not a naive comma split.
SH_DELIV_TTL = (P + "spf:deliverable-acceptance-criteria a spf:Deliverable .\n"
                    "spf:deliverable-affinity-map a spf:Deliverable .\n")
SH_WS_TTL = (P + "spf:workshop-kickoff-workshop a spf:Workshop .\n"
                 "spf:workshop-demo-deck-workshop a spf:Workshop .\n")


def sh_row(name="Client", desc="a party the work serves or answers to",
           delivs="Acceptance Criteria", workshops="Kickoff Workshop"):
    return {"Name": name, "Stakeholder Description": desc,
            "Deliverables": delivs, "Workshops": workshops}


def sh_base():
    # Client: one deliverable, one workshop. End-user: two deliverables, and two
    # workshops one of which has a comma in its name (quoted inside the cell).
    return [sh_row("Client", delivs="Acceptance Criteria", workshops="Kickoff Workshop"),
            sh_row("End-user", desc="", delivs="Acceptance Criteria,Affinity Map",
                   workshops='Kickoff Workshop,"Demo, Deck Workshop"')]


def sh_ws_base():
    # workshops.csv mirror ("Who Takes Part"): agrees with sh_base's workshop links
    # exactly (Kickoff -> Client + End-user; Demo, Deck -> End-user).
    return [{"Workshop Name": "Kickoff Workshop", "Who Takes Part": "Client,End-user"},
            {"Workshop Name": "Demo, Deck Workshop", "Who Takes Part": "End-user"}]


def sh(tmp, rows=None, schema_text=None, drop=None, remove=None, raw=None,
       ws_rows=None, ws_drop=None, deliv_ttl=None, ws_ttl=None, rm_ttl=None):
    src = Path(tmp) / "src"
    shutil.rmtree(src, ignore_errors=True)
    src.mkdir()
    write_csv(src / "stakeholders.csv", [c for c in SH_COLS if c != drop],
              sh_base() if rows is None else rows)
    write_csv(src / "workshops.csv",
              [c for c in ["Workshop Name", "Who Takes Part"] if c != ws_drop],
              sh_ws_base() if ws_rows is None else ws_rows)
    dttl = Path(tmp) / "deliverables.ttl"
    dttl.write_text(SH_DELIV_TTL if deliv_ttl is None else deliv_ttl, encoding="utf-8")
    wttl = Path(tmp) / "workshops.ttl"
    wttl.write_text(SH_WS_TTL if ws_ttl is None else ws_ttl, encoding="utf-8")
    if raw is not None:
        (src / "stakeholders.csv").write_bytes(raw)
    if remove:
        (src / remove).unlink()
    for n in (rm_ttl or []):
        (Path(tmp) / n).unlink()
    schema = SCHEMA
    if schema_text is not None:
        schema = Path(tmp) / "schema.ttl"
        schema.write_text(schema_text, encoding="utf-8")
    out = Path(tmp) / "out.ttl"
    out.unlink(missing_ok=True)
    rc, msg = run([SH_GEN, "--src-dir", src, "--schema", schema, "--out", out,
                   "--deliverables-ttl", dttl, "--workshops-ttl", wttl])
    return rc, msg, out.exists()


with tempfile.TemporaryDirectory() as tmp:
    # The generated header comment names the class, so read the DATA BODY only for
    # substring checks (a whole-file check would false-match the banner).
    def sh_body(path):
        text = Path(path).read_text(encoding="utf-8")
        return "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith("#"))

    rc, msg, wrote = sh(tmp)
    check(rc == 0 and wrote, "CONTROL valid stakeholders -> exit 0 + file", msg)
    ctrl_body = sh_body(Path(tmp) / "out.ttl") if wrote else ""
    check("spf:stakeholder-client a spf:Stakeholder" in ctrl_body
          and 'rdfs:comment' in ctrl_body,
          "CONTROL (desc present) emits a Stakeholder with label and rdfs:comment",
          ctrl_body[-400:])
    # both owned links present, in the right directions.
    check("spf:stakeholderParticipatesInWorkshop" in ctrl_body
          and "spf:workshop-kickoff-workshop" in ctrl_body
          and "spf:deliverable-acceptance-criteria spf:deliverableServesStakeholder" in ctrl_body,
          "CONTROL emits workshop link (stakeholder->workshop) and deliverable link "
          "(deliverable->stakeholder)", ctrl_body[-500:])
    # the comma-bearing workshop name resolved -> the inner-CSV cell split works
    # (a naive comma split would have shattered it into two unknown names).
    check("spf:workshop-demo-deck-workshop" in ctrl_body,
          "CONTROL resolves a quoted comma-bearing workshop name (inner cell split)",
          ctrl_body[-500:])
    # inverse-once: neither reverse is materialised.
    check("spf:servedBy" not in ctrl_body and "spf:workshopInvolvesStakeholder" not in ctrl_body,
          "CONTROL stores neither reverse (servedBy / workshopInvolvesStakeholder)",
          ctrl_body[-500:])

    # OPTIONAL description: blank is legitimate (the real case) -> exit 0, no comment.
    # Derive from sh_base so the workshop links still match the default mirror; blank
    # the one row that carries a description (End-user is already blank in the base).
    bd_rows = sh_base()
    bd_rows[0] = dict(bd_rows[0], **{"Stakeholder Description": ""})
    rc, msg, wrote = sh(tmp, rows=bd_rows)
    blank_desc = sh_body(Path(tmp) / "out.ttl") if wrote else "rdfs:comment"
    check(rc == 0 and wrote and "rdfs:comment" not in blank_desc
          and "spf:stakeholder-client a spf:Stakeholder" in blank_desc,
          "blank description -> exit 0, label only, no rdfs:comment emitted", msg)

    # a stakeholder with no workshops is legitimate (no workshop-link triple).
    rc, msg, wrote = sh(tmp, rows=[sh_row("Client", workshops=""),
                                   sh_row("End-user", desc="", workshops="")],
                        ws_rows=[{"Workshop Name": "Kickoff Workshop", "Who Takes Part": ""}])
    no_ws = sh_body(Path(tmp) / "out.ttl") if wrote else "x"
    check(rc == 0 and wrote and "spf:stakeholderParticipatesInWorkshop" not in no_ws,
          "stakeholder with no workshops -> exit 0, no workshop-link triple", msg)

    for label, kw, needle in [
        ("source csv missing", {"remove": "stakeholders.csv"}, "input not found"),
        ("workshops.csv missing", {"remove": "workshops.csv"}, "input not found"),
        ("deliverables.ttl missing", {"rm_ttl": ["deliverables.ttl"]}, "input not found"),
        ("workshops.ttl missing", {"rm_ttl": ["workshops.ttl"]}, "input not found"),
        ("schema lacks the class",
         {"schema_text": swap(SCHEMA_TEXT, "spf:Stakeholder a owl:Class",
                              "spf:Stakeholder a owl:Thing")},
         "as an owl:Class"),
        ("schema with no spf prefix",
         {"schema_text": SCHEMA_TEXT.replace("@prefix spf:", "@prefix zzz:", 1)},
         "no '@prefix spf:' line found"),
        ("unparsable schema",
         {"schema_text": "@prefix spf: <https://x/ns#> .\nthis is not turtle\n"},
         "could not parse schema"),
        # --- schema shape: deliverable link (reused serves family) ---
        ("deliverable link not a sub-property of serves",
         {"schema_text": swap(SCHEMA_TEXT,
             "spf:deliverableServesStakeholder rdfs:subPropertyOf spf:serves ; rdfs:domain spf:Deliverable",
             "spf:deliverableServesStakeholder rdfs:domain spf:Deliverable")},
         "must be rdfs:subPropertyOf spf:serves"),
        ("serves is not an object property",
         {"schema_text": swap(SCHEMA_TEXT, "spf:serves a owl:ObjectProperty",
                              "spf:serves a owl:Thing")},
         "spf:serves as an owl:ObjectProperty"),
        ("deliverable link wrong domain",
         {"schema_text": swap(SCHEMA_TEXT,
             "rdfs:subPropertyOf spf:serves ; rdfs:domain spf:Deliverable",
             "rdfs:subPropertyOf spf:serves ; rdfs:domain spf:Thing")},
         "must have rdfs:domain spf:Deliverable"),
        ("serves wrong range",
         {"schema_text": swap(SCHEMA_TEXT,
             "rdfs:range spf:Stakeholder ; owl:inverseOf spf:servedBy",
             "rdfs:range spf:Thing ; owl:inverseOf spf:servedBy")},
         "spf:serves must have rdfs:range spf:Stakeholder"),
        # --- schema shape: workshop link (new property) ---
        ("workshop link not an object property",
         {"schema_text": swap(SCHEMA_TEXT,
             "spf:stakeholderParticipatesInWorkshop a owl:ObjectProperty",
             "spf:stakeholderParticipatesInWorkshop a owl:Thing")},
         "as an owl:ObjectProperty"),
        ("workshop link wrong domain",
         {"schema_text": swap(SCHEMA_TEXT,
             "rdfs:domain spf:Stakeholder ; rdfs:range spf:Workshop",
             "rdfs:domain spf:Thing ; rdfs:range spf:Workshop")},
         "must have rdfs:domain spf:Stakeholder"),
        ("workshop link wrong range",
         {"schema_text": swap(SCHEMA_TEXT,
             "rdfs:range spf:Workshop ; owl:inverseOf spf:workshopInvolvesStakeholder",
             "rdfs:range spf:Thing ; owl:inverseOf spf:workshopInvolvesStakeholder")},
         "must have rdfs:range spf:Workshop"),
        # --- referential integrity ---
        ("lists unknown deliverable",
         {"rows": [sh_row("Client", delivs="No Such Deliverable"), sh_row("End-user", desc="")]},
         "unknown deliverable"),
        ("lists unknown workshop",
         {"rows": [sh_row("Client", workshops="No Such Workshop"), sh_row("End-user", desc="")]},
         "unknown workshop"),
        ("deliverables.ttl types no Deliverable", {"deliv_ttl": P},
         "no spf:Deliverable individuals"),
        ("workshops.ttl types no Workshop", {"ws_ttl": P},
         "no spf:Workshop individuals"),
        ("deliverables.ttl unparsable",
         {"deliv_ttl": "@prefix spf: <https://x/ns#> .\nnot turtle\n"}, "could not parse"),
        ("workshops.ttl unparsable",
         {"ws_ttl": "@prefix spf: <https://x/ns#> .\nnot turtle\n"}, "could not parse"),
        # --- workshop MIRROR gate, both directions ---
        ("workshop mirror: pair only on stakeholder side",
         {"ws_rows": [{"Workshop Name": "Kickoff Workshop", "Who Takes Part": "End-user"},
                      {"Workshop Name": "Demo, Deck Workshop", "Who Takes Part": "End-user"}]},
         "WORKSHOP MIRROR mismatch"),
        ("workshop mirror: pair only on workshop side",
         {"ws_rows": [{"Workshop Name": "Kickoff Workshop", "Who Takes Part": "Client,End-user"},
                      {"Workshop Name": "Demo, Deck Workshop", "Who Takes Part": "Client,End-user"}]},
         "WORKSHOP MIRROR mismatch"),
        ("workshop mirror column missing", {"ws_drop": "Who Takes Part"},
         "missing the mirror column"),
        ("Who Takes Part names unknown stakeholder",
         {"ws_rows": [{"Workshop Name": "Kickoff Workshop", "Who Takes Part": "Client,End-user"},
                      {"Workshop Name": "Demo, Deck Workshop", "Who Takes Part": "End-user,Ghost"}]},
         "names unknown stakeholder"),
        # --- generic file-identity / slug / decode guards ---
        ("header-only file", {"rows": []}, "has no rows"),
        ("consumed column removed (file-identity guard)", {"drop": "Stakeholder Description"},
         "is missing consumed column"),
        ("name slugs to empty", {"rows": [sh_row("!!!"), sh_row("End-user", desc="")]},
         "produces an empty slug"),
        ("two names collide to one slug",
         {"rows": [sh_row("Client!"), sh_row("Client?")]}, "collide to one slug"),
        ("row with data but a blank name",
         {"rows": [dict(sh_row("Client"), **{"Name": ""}), sh_row("End-user", desc="")]},
         "row has data but a blank"),
        ("undecodable file",
         {"raw": b"Name\n\x81\x81 bad bytes\n"}, "could not decode"),
    ]:
        rc, msg, wrote = sh(tmp, **kw)
        must_fail(label, rc, msg, needle, wrote)

# =====================================================================
#  16. tools/build_milestone_contributions.py
#      The G2 serving-layer weights (activity/skill/practice/duty -> milestone,
#      docs/adr/0001, 0002, 0003). Focus: every kind's computed weight is CORRECT and
#      byte-reproducible (the recompute-and-diff gate that keeps the materialized
#      weight a pure function of the owned edges and so unable to drift), the All
#      Milestones aggregate is excluded, and every fail-closed path (schema shape,
#      referential integrity, drained input, ambiguous aggregate, IRI collision)
#      stops before any write. Controls assert a hand-worked weight for each kind;
#      the independent recompute covers all four kinds.
# =====================================================================
print("build_milestone_contributions.py")

from rdflib import RDFS, URIRef  # noqa: E402  (used only in this section)

MC_GEN = REPO / "tools" / "build_milestone_contributions.py"
RDFS_P = "@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .\n"
# alpha applies skill sx and practice px; beta applies skill sy (no practice). The
# skill/practice weights compose deliverable->activity with these activity edges.
MC_ACT = (P + "spf:activity-alpha a spf:Activity ; "
              "spf:activityRequiresSkill spf:skill-sx ; "
              "spf:activityInvolvesPractice spf:practice-px .\n"
              "spf:activity-beta a spf:Activity ; "
              "spf:activityRequiresSkill spf:skill-sy .\n")
MC_SKILL = P + "spf:skill-sx a spf:Skill .\nspf:skill-sy a spf:Skill .\n"
MC_PRACTICE = P + "spf:practice-px a spf:Practice .\n"
# duty dx is responsible for d1 and d2 (both mark milestone one).
MC_DUTY = (P + "spf:duty-dx a spf:Duty ; "
               "spf:dutyResponsibleForDeliverable spf:deliverable-d1 , spf:deliverable-d2 .\n")
MC_MILE = (P + RDFS_P +
           'spf:milestone-one a spf:Milestone ; rdfs:label "One"@en .\n'
           'spf:milestone-two a spf:Milestone ; rdfs:label "Two"@en .\n'
           'spf:milestone-all a spf:Milestone ; rdfs:label "All Milestones"@en .\n')
# Hand-worked weights (aggregate excluded). ACTIVITY: (alpha,one)=2 [d1,d2],
# (beta,one)=1 [d2], (alpha,two)=1 [d3]. SKILL (via activity): (sx,one)=2 [d1,d2],
# (sy,one)=1 [d2], (sx,two)=1 [d3]. PRACTICE: (px,one)=2 [d1,d2], (px,two)=1 [d3].
# DUTY: (dx,one)=2 [d1,d2]. d4 marks only the aggregate and must yield NO node.
MC_DELIV = (P +
            "spf:deliverable-d1 a spf:Deliverable ; "
            "spf:deliverableMarksMilestone spf:milestone-one ; "
            "spf:deliverableRequiresActivity spf:activity-alpha .\n"
            "spf:deliverable-d2 a spf:Deliverable ; "
            "spf:deliverableMarksMilestone spf:milestone-one ; "
            "spf:deliverableRequiresActivity spf:activity-alpha , spf:activity-beta .\n"
            "spf:deliverable-d3 a spf:Deliverable ; "
            "spf:deliverableMarksMilestone spf:milestone-two ; "
            "spf:deliverableRequiresActivity spf:activity-alpha .\n"
            "spf:deliverable-d4 a spf:Deliverable ; "
            "spf:deliverableMarksMilestone spf:milestone-all ; "
            "spf:deliverableRequiresActivity spf:activity-alpha .\n")


def mc(tmp, deliv=MC_DELIV, act=MC_ACT, mile=MC_MILE, skill=MC_SKILL,
       practice=MC_PRACTICE, duty=MC_DUTY, schema_text=None, remove=None):
    d = Path(tmp)
    (d / "activities.ttl").write_text(act, encoding="utf-8")
    (d / "milestones.ttl").write_text(mile, encoding="utf-8")
    (d / "deliverables.ttl").write_text(deliv, encoding="utf-8")
    (d / "skills.ttl").write_text(skill, encoding="utf-8")
    (d / "practices.ttl").write_text(practice, encoding="utf-8")
    (d / "duties.ttl").write_text(duty, encoding="utf-8")
    schema = SCHEMA
    if schema_text is not None:
        schema = d / "schema.ttl"
        schema.write_text(schema_text, encoding="utf-8")
    if remove:
        (d / remove).unlink()
    out = d / "out.ttl"
    out.unlink(missing_ok=True)
    rc, msg = run([MC_GEN, "--schema", schema,
                   "--deliverables-ttl", d / "deliverables.ttl",
                   "--activities-ttl", d / "activities.ttl",
                   "--milestones-ttl", d / "milestones.ttl",
                   "--skills-ttl", d / "skills.ttl",
                   "--practices-ttl", d / "practices.ttl",
                   "--duties-ttl", d / "duties.ttl", "--out", out])
    return rc, msg, out.exists()


with tempfile.TemporaryDirectory() as tmp:
    rc, msg, wrote = mc(tmp)
    check(rc == 0 and wrote, "MC CONTROL valid graph -> exit 0 + file", msg)
    ctrl = (Path(tmp) / "out.ttl").read_text(encoding="utf-8") if wrote else ""
    weighted_block = ("spf:contribution-alpha-for-one a spf:MilestoneContribution ;\n"
                      "    spf:contributionFromActivity spf:activity-alpha ;\n"
                      "    spf:contributionToMilestone spf:milestone-one ;\n"
                      "    spf:contributionWeight 2 .")
    check(weighted_block in ctrl,
          "MC CONTROL weight(alpha,one)=2 counted from two deliverables", ctrl[-500:])
    check("for-all" not in ctrl and "milestone-all" not in ctrl,
          "MC CONTROL excludes the All Milestones aggregate (no aggregate node)", ctrl[-500:])
    # the three new kinds (G2b): skill/practice/duty, tagged IRIs, same node shape.
    skill_block = ("spf:contribution-skill-sx-for-one a spf:MilestoneContribution ;\n"
                   "    spf:contributionFromSkill spf:skill-sx ;\n"
                   "    spf:contributionToMilestone spf:milestone-one ;\n"
                   "    spf:contributionWeight 2 .")
    check(skill_block in ctrl,
          "MC CONTROL weight(sx,one)=2 via activity->skill composition", ctrl[-900:])
    practice_block = ("spf:contribution-practice-px-for-one a spf:MilestoneContribution ;\n"
                      "    spf:contributionFromPractice spf:practice-px ;\n"
                      "    spf:contributionToMilestone spf:milestone-one ;\n"
                      "    spf:contributionWeight 2 .")
    check(practice_block in ctrl,
          "MC CONTROL weight(px,one)=2 via activity->practice composition", ctrl[-900:])
    duty_block = ("spf:contribution-duty-dx-for-one a spf:MilestoneContribution ;\n"
                  "    spf:contributionFromDuty spf:duty-dx ;\n"
                  "    spf:contributionToMilestone spf:milestone-one ;\n"
                  "    spf:contributionWeight 2 .")
    check(duty_block in ctrl,
          "MC CONTROL weight(dx,one)=2 from duty-owned deliverables", ctrl[-900:])

# recompute-and-diff against the REAL repo data: the committed file must equal a
# fresh rebuild (byte-for-byte), and an INDEPENDENT recomputation of the weights
# must match it. A hand-edited weight breaks both.
with tempfile.TemporaryDirectory() as tmp:
    out = Path(tmp) / "rebuilt.ttl"
    rc, msg = run([MC_GEN, "--out", out])
    committed = (REPO / "data" / "milestone-contributions.ttl").read_text(encoding="utf-8")
    check(rc == 0 and out.exists() and out.read_text(encoding="utf-8") == committed,
          "MC recompute-and-diff: rebuild equals the committed file byte-for-byte", msg)

    def u(n):
        return URIRef(NS + n)

    def emap(g, pred):
        m = {}
        for s, _, o in g.triples((None, u(pred), None)):
            m.setdefault(s, set()).add(o)
        return m
    dg = Graph(); dg.parse(str(REPO / "data" / "deliverables.ttl"), format="turtle")
    mg = Graph(); mg.parse(str(REPO / "data" / "milestones.ttl"), format="turtle")
    ag = Graph(); ag.parse(str(REPO / "data" / "activities.ttl"), format="turtle")
    ug = Graph(); ug.parse(str(REPO / "data" / "duties.ttl"), format="turtle")
    agg = {m for m in mg.subjects(RDF.type, u("Milestone"))
           if "All Milestones" in {str(o) for o in mg.objects(m, RDFS.label)}}
    marks = emap(dg, "deliverableMarksMilestone")
    req = emap(dg, "deliverableRequiresActivity")
    act_skill = emap(ag, "activityRequiresSkill")
    act_practice = emap(ag, "activityInvolvesPractice")
    duty_deliv = emap(ug, "dutyResponsibleForDeliverable")
    deliv_duty = {}
    for dt, delivs in duty_deliv.items():
        for d_ in delivs:
            deliv_duty.setdefault(d_, set()).add(dt)
    # INDEPENDENT recompute of all four kinds, keyed by (prop, entity, milestone).
    exp = {}
    for dd, ms in marks.items():
        nonagg = [m for m in ms if m not in agg]
        if not nonagg:
            continue
        acts = req.get(dd, set())
        kinds = {
            "contributionFromActivity": acts,
            "contributionFromSkill": set().union(*(act_skill.get(a, set()) for a in acts)) if acts else set(),
            "contributionFromPractice": set().union(*(act_practice.get(a, set()) for a in acts)) if acts else set(),
            "contributionFromDuty": deliv_duty.get(dd, set()),
        }
        for prop, ents in kinds.items():
            for e in ents:
                for m in nonagg:
                    exp[(prop, e, m)] = exp.get((prop, e, m), 0) + 1
    cg = Graph(); cg.parse(str(out), format="turtle")
    got = {}
    for node in cg.subjects(RDF.type, u("MilestoneContribution")):
        m = next(cg.objects(node, u("contributionToMilestone")))
        wt = int(next(cg.objects(node, u("contributionWeight"))))
        for prop in ("contributionFromActivity", "contributionFromSkill",
                     "contributionFromPractice", "contributionFromDuty"):
            for e in cg.objects(node, u(prop)):
                got[(prop, e, m)] = wt
    check(got == exp and len(got) > 0,
          "MC independent recompute equals the committed weights (all four kinds)",
          f"expected {len(exp)} triples, got {len(got)}")

    MC_CLS = URIRef(NS + "MilestoneContribution")
    MC_W = URIRef(NS + "contributionWeight")
    for label, kw, needle in [
        ("MC schema missing the class",
         {"schema_text": schema_without(RDF.type, subject=MC_CLS)},
         "does not declare spf:MilestoneContribution"),
        ("MC weight not a datatype property",
         {"schema_text": schema_without(RDF.type, subject=MC_W)},
         "does not declare spf:contributionWeight"),
        ("MC edge points at an untyped activity",
         {"deliv": P + "spf:deliverable-d1 a spf:Deliverable ; "
          "spf:deliverableMarksMilestone spf:milestone-one ; "
          "spf:deliverableRequiresActivity spf:activity-ghost .\n"},
         "not a typed activity"),
        ("MC edge points at an untyped milestone",
         {"deliv": P + "spf:deliverable-d1 a spf:Deliverable ; "
          "spf:deliverableMarksMilestone spf:milestone-ghost ; "
          "spf:deliverableRequiresActivity spf:activity-alpha .\n"},
         "not a typed milestone"),
        ("MC no marks edges (drained input)",
         {"deliv": P + "spf:deliverable-d1 a spf:Deliverable ; "
          "spf:deliverableRequiresActivity spf:activity-alpha .\n"},
         "no spf:deliverableMarksMilestone edges"),
        ("MC no requires edges (drained input)",
         {"deliv": P + "spf:deliverable-d1 a spf:Deliverable ; "
          "spf:deliverableMarksMilestone spf:milestone-one .\n"},
         "no spf:deliverableRequiresActivity edges"),
        ("MC ambiguous aggregate (two 'All Milestones')",
         {"mile": P + RDFS_P +
          'spf:milestone-one a spf:Milestone ; rdfs:label "All Milestones"@en .\n'
          'spf:milestone-two a spf:Milestone ; rdfs:label "All Milestones"@en .\n'},
         "more than one milestone is labelled"),
        ("MC only the aggregate -> no contributions",
         {"deliv": P + "spf:deliverable-d4 a spf:Deliverable ; "
          "spf:deliverableMarksMilestone spf:milestone-all ; "
          "spf:deliverableRequiresActivity spf:activity-alpha .\n",
          # dx must point at a deliverable that EXISTS here, or the duty referential
          # check would fire before the no-contributions check we are exercising.
          "duty": P + "spf:duty-dx a spf:Duty ; "
          "spf:dutyResponsibleForDeliverable spf:deliverable-d4 .\n"},
         "no (activity, milestone) contributions computed"),
        ("MC activities.ttl types no Activity", {"act": P}, "no spf:Activity individuals"),
        ("MC milestones.ttl types no Milestone", {"mile": P}, "no spf:Milestone individuals"),
        ("MC deliverables.ttl missing", {"remove": "deliverables.ttl"}, "input not found"),
        # two distinct (activity, milestone) pairs whose names straddle the "-for-"
        # separator collide to one contribution IRI
        # ("foo-for-bar", "baz") and ("foo", "bar-for-baz") both -> contribution-foo-for-bar-for-baz
        ("MC two pairs collide to one contribution IRI",
         {"act": P + "spf:activity-foo-for-bar a spf:Activity ; "
                     "spf:activityRequiresSkill spf:skill-sx ; "
                     "spf:activityInvolvesPractice spf:practice-px .\n"
                     "spf:activity-foo a spf:Activity .\n",
          "mile": P + RDFS_P +
          'spf:milestone-baz a spf:Milestone ; rdfs:label "Baz"@en .\n'
          'spf:milestone-bar-for-baz a spf:Milestone ; rdfs:label "Bar Baz"@en .\n',
          "deliv": P + "spf:deliverable-d1 a spf:Deliverable ; "
          "spf:deliverableMarksMilestone spf:milestone-baz ; "
          "spf:deliverableRequiresActivity spf:activity-foo-for-bar .\n"
          "spf:deliverable-d2 a spf:Deliverable ; "
          "spf:deliverableMarksMilestone spf:milestone-bar-for-baz ; "
          "spf:deliverableRequiresActivity spf:activity-foo .\n",
          # dx points at d1/d2 which exist here, so the duty edge stays referential-valid.
          "duty": P + "spf:duty-dx a spf:Duty ; "
          "spf:dutyResponsibleForDeliverable spf:deliverable-d1 , spf:deliverable-d2 .\n"},
         "collide to one contribution IRI"),
        # --- the skill / practice / duty increment (0.34.0, ADR-0003) ---
        ("MC schema missing contributionFromSkill",
         {"schema_text": schema_without(RDF.type, subject=URIRef(NS + "contributionFromSkill"))},
         "does not declare spf:contributionFromSkill"),
        ("MC no activityRequiresSkill edges (drained input)",
         {"act": P + "spf:activity-alpha a spf:Activity .\n"
                     "spf:activity-beta a spf:Activity .\n"},
         "no spf:activityRequiresSkill edges"),
        ("MC no activityInvolvesPractice edges (drained input)",
         {"act": P + "spf:activity-alpha a spf:Activity ; "
                     "spf:activityRequiresSkill spf:skill-sx .\n"
                     "spf:activity-beta a spf:Activity ; "
                     "spf:activityRequiresSkill spf:skill-sy .\n"},
         "no spf:activityInvolvesPractice edges"),
        ("MC no dutyResponsibleForDeliverable edges (drained input)",
         {"duty": P + "spf:duty-dx a spf:Duty .\n"},
         "no spf:dutyResponsibleForDeliverable edges"),
        ("MC activity->skill points at an untyped skill",
         {"act": P + "spf:activity-alpha a spf:Activity ; "
                     "spf:activityRequiresSkill spf:skill-ghost .\n"
                     "spf:activity-beta a spf:Activity ; "
                     "spf:activityInvolvesPractice spf:practice-px .\n"},
         "not a typed skill"),
        ("MC activity->practice points at an untyped practice",
         {"act": P + "spf:activity-alpha a spf:Activity ; "
                     "spf:activityRequiresSkill spf:skill-sx ; "
                     "spf:activityInvolvesPractice spf:practice-ghost .\n"
                     "spf:activity-beta a spf:Activity .\n"},
         "not a typed practice"),
        ("MC duty->deliverable points at an untyped deliverable",
         {"duty": P + "spf:duty-dx a spf:Duty ; "
                      "spf:dutyResponsibleForDeliverable spf:deliverable-ghost .\n"},
         "not a typed deliverable"),
        # pins the per-kind zero-contribution message for a NON-activity kind: alpha
        # (the only required activity) has no skill, so skill weights are empty while
        # gamma keeps activityRequiresSkill non-empty (past the drained-edge guard).
        ("MC a kind computes zero contributions (skill)",
         {"act": P + "spf:activity-alpha a spf:Activity .\n"
                     "spf:activity-gamma a spf:Activity ; "
                     "spf:activityRequiresSkill spf:skill-sx ; "
                     "spf:activityInvolvesPractice spf:practice-px .\n",
          "deliv": P + "spf:deliverable-d1 a spf:Deliverable ; "
          "spf:deliverableMarksMilestone spf:milestone-one ; "
          "spf:deliverableRequiresActivity spf:activity-alpha .\n",
          "duty": P + "spf:duty-dx a spf:Duty ; "
          "spf:dutyResponsibleForDeliverable spf:deliverable-d1 .\n"},
         "no (skill, milestone) contributions computed"),
        ("MC skills.ttl types no Skill", {"skill": P}, "no spf:Skill individuals"),
        ("MC practices.ttl types no Practice", {"practice": P}, "no spf:Practice individuals"),
        ("MC duties.ttl types no Duty", {"duty": P}, "no spf:Duty individuals"),
    ]:
        rc, msg, wrote = mc(tmp, **kw)
        must_fail(label, rc, msg, needle, wrote)


# =====================================================================
#  16b. tools/build_tool_instances.py
#       Self-owned Tool class: required label/comment/category/features, optional
#       direct-competitors and the homepage/docs seeAlso URLs. Fail-closed gates.
# =====================================================================
print("build_tool_instances.py")

TOOL_GEN = REPO / "tools" / "build_tool_instances.py"
TOOL_COLS = ["Tool Name", "Data Type", "Tool Description", "Category", "Tool Features",
             "Tool Direct Competitors", "Tool URL", "Where Can I Learn More?"]
TOOL_PROSE_DECL = 'spf:toolCategory a owl:DatatypeProperty ; rdfs:label "tool category"'
TOOL_DOMAIN = ('skos:definition "The category of work the tool serves, as a prose list."@en ;\n'
               '    rdfs:domain spf:Tool .')


def tool_row(name="Figma", dtype="Tool", desc="A design tool.", cat="User Experience",
             feat="1. Design screens", comp="1. [Sketch](https://sketch.com/)",
             url="https://figma.com", learn="https://help.figma.com/"):
    return {"Tool Name": name, "Data Type": dtype, "Tool Description": desc,
            "Category": cat, "Tool Features": feat, "Tool Direct Competitors": comp,
            "Tool URL": url, "Where Can I Learn More?": learn}


def tool_base():
    return [tool_row("Figma"),
            tool_row("Trello", url="https://trello.com", learn="https://trello.com/guide")]


def tgen(tmp, rows=None, schema_text=None, drop=None, remove=None, raw=None):
    src = Path(tmp) / "src"
    shutil.rmtree(src, ignore_errors=True)
    src.mkdir()
    write_csv(src / "tools.csv", [c for c in TOOL_COLS if c != drop],
              tool_base() if rows is None else rows)
    if raw is not None:
        (src / "tools.csv").write_bytes(raw)
    if remove:
        (src / remove).unlink()
    schema = SCHEMA
    if schema_text is not None:
        schema = Path(tmp) / "schema.ttl"
        schema.write_text(schema_text, encoding="utf-8")
    out = Path(tmp) / "out.ttl"
    out.unlink(missing_ok=True)
    rc, msg = run([TOOL_GEN, "--src-dir", src, "--schema", schema, "--out", out])
    return rc, msg, out.exists()


with tempfile.TemporaryDirectory() as tmp:
    rc, msg, wrote = tgen(tmp)
    check(rc == 0 and wrote, "TOOL CONTROL valid tools -> exit 0 + file", msg)
    ctrl_out = (Path(tmp) / "out.ttl").read_text(encoding="utf-8") if wrote else ""
    check("spf:tool-figma a spf:Tool" in ctrl_out and "spf:toolCategory" in ctrl_out
          and "spf:toolFeatures" in ctrl_out and "rdfs:seeAlso <https://figma.com>" in ctrl_out,
          "TOOL CONTROL emits a Tool individual with category, features, seeAlso", ctrl_out[-500:])

    # optional fields blank (competitors, url, learn-more) must STILL pass -- they are
    # optional, not required. If a mutation made any required, this goes red.
    rc, msg, wrote = tgen(tmp, rows=[dict(tool_row("Figma"), **{"Tool Direct Competitors": "",
                          "Tool URL": "", "Where Can I Learn More?": ""}), tool_row("Trello")])
    opt_out = (Path(tmp) / "out.ttl").read_text(encoding="utf-8") if wrote else ""
    check(rc == 0 and wrote and "spf:tool-figma a spf:Tool" in opt_out,
          "TOOL optional fields blank -> still exit 0 + file", msg)

    for label, kw, needle in [
        ("TOOL source csv missing", {"remove": "tools.csv"}, "input not found"),
        ("TOOL schema lacks the class",
         {"schema_text": swap(SCHEMA_TEXT, "spf:Tool a owl:Class", "spf:Tool a owl:Thing")},
         "as an owl:Class"),
        ("TOOL schema prose field not a DatatypeProperty",
         {"schema_text": swap(SCHEMA_TEXT, TOOL_PROSE_DECL,
                              TOOL_PROSE_DECL.replace("owl:DatatypeProperty", "owl:ObjectProperty"))},
         "spf:toolCategory as an owl:DatatypeProperty"),
        ("TOOL schema prose field domain not the class",
         {"schema_text": swap(SCHEMA_TEXT, TOOL_DOMAIN,
                              TOOL_DOMAIN.replace(" ;\n    rdfs:domain spf:Tool", ""))},
         "must have rdfs:domain spf:Tool"),
        ("TOOL schema with no spf prefix",
         {"schema_text": SCHEMA_TEXT.replace("@prefix spf:", "@prefix zzz:", 1)},
         "no '@prefix spf:' line found"),
        ("TOOL unparsable schema",
         {"schema_text": "@prefix spf: <https://x/ns#> .\nthis is not turtle\n"},
         "could not parse schema"),
        ("TOOL header-only file", {"rows": []}, "has no rows"),
        ("TOOL consumed column removed", {"drop": "Category"}, "is missing consumed column"),
        ("TOOL Data Type not Tool",
         {"rows": [dict(tool_row("Figma"), **{"Data Type": "Workshop"}), tool_row("Trello")]},
         "expected 'Tool'"),
        ("TOOL blank required field",
         {"rows": [dict(tool_row("Figma"), **{"Category": ""}), tool_row("Trello")]},
         "a required written field"),
        ("TOOL name slugs to empty", {"rows": [tool_row("!!!"), tool_row("Trello")]},
         "produces an empty slug"),
        ("TOOL two names collide to one slug",
         {"rows": [tool_row("Figma!"), tool_row("Figma?")]}, "collide to one slug"),
        ("TOOL row with data but a blank name",
         {"rows": [dict(tool_row("Figma"), **{"Tool Name": ""}), tool_row("Trello")]},
         "row has data but a blank"),
        ("TOOL undecodable file",
         {"raw": b"Tool Name\n\x81\x81 bad bytes\n"}, "could not decode"),
        ("TOOL url column non-blank but no http",
         {"rows": [dict(tool_row("Figma"), **{"Tool URL": "figma dot com"}), tool_row("Trello")]},
         "holds no http(s) URL"),
    ]:
        rc, msg, wrote = tgen(tmp, **kw)
        must_fail(label, rc, msg, needle, wrote)


# =====================================================================
#  17. the source-of-truth registry (ADR-0004)
#      The structural anti-drift keystone. check_ontology.py (CI, repo files
#      only) proves every stored entity-link predicate is registered with one
#      owner and that owner and duplicate columns are disjoint, so a known
#      duplicate column can never be registered as an owner. check_source_fidelity.py
#      (build-time, needs the CSVs) cross-checks each declared duplicate against its
#      owner and fails closed on undeclared drift.
# =====================================================================
print("source-of-truth registry")

import json as _json           # noqa: E402  (used only in this section)
import copy as _copy           # noqa: E402

REG = REPO / "ontology" / "source-of-truth.json"
REG_OBJ = _json.loads(REG.read_text(encoding="utf-8"))
CHECK_FID = REPO / "tools" / "check_source_fidelity.py"


def reg_mut(fn):
    o = _copy.deepcopy(REG_OBJ)
    fn(o)
    return _json.dumps(o)


with tempfile.TemporaryDirectory() as tmp:
    rc, msg = gate(tmp, registry_text=_json.dumps(REG_OBJ))
    check(rc == 0 and "source-of-truth:" in msg,
          "SOT CONTROL real registry -> exit 0 + reported", msg)

    # a stored entity-link predicate absent from the registry (default real registry)
    must_fail("SOT unregistered stored link",
              *gate(tmp, plant="spf:job-function-engineer spf:worksAlongside spf:job-function-planted .\n"
                               "spf:job-function-planted a spf:JobFunction .\n"),
              "registry does not register")

    def add_self_duplicate(o):
        for f in o["facts"]:
            if f["predicate"] == "activityInvolvesPractice":
                f.setdefault("duplicates", []).append(
                    {"file": "activities.csv", "columns": ["Practices"], "check": "documented"})
    must_fail("SOT a column is both owner and duplicate",
              *gate(tmp, registry_text=reg_mut(add_self_duplicate)),
              "both an owner and a declared duplicate")

    def register_twice(o):
        o["facts"].append(_copy.deepcopy(o["facts"][0]))
    must_fail("SOT predicate registered twice",
              *gate(tmp, registry_text=reg_mut(register_twice)),
              "more than once")

    def register_unstored(o):
        o["facts"].append({"predicate": "worksAlongside", "role": "source",
                           "owner": {"file": "x.csv", "column": "y"}, "duplicates": []})
    must_fail("SOT registers a predicate nothing stores",
              *gate(tmp, registry_text=reg_mut(register_unstored)),
              "no data file stores it")

    def unregister_one(o):
        o["facts"] = [f for f in o["facts"] if f["predicate"] != "skillType"]
    must_fail("SOT drops a fact that data still stores",
              *gate(tmp, registry_text=reg_mut(unregister_one)),
              "registry does not register")

    must_fail("SOT registry with no facts",
              *gate(tmp, registry_text='{"facts": []}'),
              "declares no facts")
    must_fail("SOT registry file missing",
              *run([CHECK, "--schema", SCHEMA, "--data-dir", REPO / "data",
                    "--registry", Path(tmp) / "nope.json"]),
              "registry not found")

    # --- build-time fidelity check against synthetic CSV fixtures ---
    def fid(owner_csv, dup_csv, fact_dup, src=None):
        d = Path(tmp) / "fid"
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir()
        (d / "own.csv").write_text(owner_csv, encoding="utf-8")
        (d / "dup.csv").write_text(dup_csv, encoding="utf-8")
        reg = {"facts": [{"id": "t", "predicate": "p",
                          "owner": {"file": "own.csv", "column": "Required Activities"},
                          "duplicates": [fact_dup]}]}
        rp = d / "reg.json"
        rp.write_text(_json.dumps(reg), encoding="utf-8")
        return run([CHECK_FID, "--registry", rp, "--src-dir", src or d])

    OWN = "Job Function,Required Activities\nRoleX,\"A1, A2\"\n"
    base_dup = {"file": "dup.csv", "columns": ["RoleX Tasks"], "check": "owner-superset",
                "owner_key_column": "Job Function", "role_map": {"RoleX Tasks": "RoleX"},
                "allowlist": []}

    rc, msg = fid(OWN, "RoleX Tasks\n\"A1, A2\"\n\"A1, A2\"\n", base_dup)
    check(rc == 0 and "source fidelity passed" in msg,
          "FID CONTROL duplicate within owner -> exit 0", msg)

    must_fail("FID new undeclared drift edge",
              *fid(OWN, "RoleX Tasks\n\"A1, A2, A3\"\n\"A1, A2, A3\"\n", base_dup),
              "NEW drift")

    allow_dup = dict(base_dup, allowlist=[{"role": "RoleX", "activity": "A3"}])
    rc, msg = fid(OWN, "RoleX Tasks\n\"A1, A2, A3\"\n\"A1, A2, A3\"\n", allow_dup)
    check(rc == 0 and "source fidelity passed" in msg,
          "FID allowlisted drift -> exit 0", msg)

    must_fail("FID duplicate column not generic across rows",
              *fid(OWN, "RoleX Tasks\n\"A1, A2\"\n\"A1\"\n", base_dup),
              "declared generic")

    must_fail("FID owner missing the key column",
              *fid("Required Activities\n\"A1, A2\"\n", "RoleX Tasks\n\"A1\"\n", base_dup),
              "missing column 'Job Function'")

    must_fail("FID role not a value of the owner key column",
              *fid("Job Function,Required Activities\nOther,\"A1\"\n",
                   "RoleX Tasks\n\"A1\"\n", base_dup),
              "is not a value of")

    # --- owner-superset-reverse: a per-row reverse pointer (the F4 duty->deliverable shape) ---
    def fid_rev(owner_csv, dup_csv, fact_dup):
        d = Path(tmp) / "fidrev"
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir()
        (d / "own.csv").write_text(owner_csv, encoding="utf-8")
        (d / "dup.csv").write_text(dup_csv, encoding="utf-8")
        reg = {"facts": [{"id": "t", "predicate": "p",
                          "owner": {"file": "own.csv", "column": "Objects"},
                          "duplicates": [fact_dup]}]}
        rp = d / "reg.json"
        rp.write_text(_json.dumps(reg), encoding="utf-8")
        return run([CHECK_FID, "--registry", rp, "--src-dir", d])

    OWN_REV = "Owner,Objects\nD1,\"X, Y\"\nD2,\"Z\"\n"
    base_rev = {"file": "dup.csv", "columns": ["Owner Of It"], "check": "owner-superset-reverse",
                "owner_key_column": "Owner", "dup_subject_column": "Object",
                "dup_pointer_column": "Owner Of It", "allowlist": []}

    rc, msg = fid_rev(OWN_REV, "Object,Owner Of It\nX,D1\nY,D1\nZ,D2\n", base_rev)
    check(rc == 0 and "source fidelity passed" in msg,
          "FID-REV CONTROL reverse pointer within owner -> exit 0", msg)

    # the owner-superset ASYMMETRY: the owner may hold edges the duplicate omits (the 14
    # real owner-only edges). This must PASS and be reported, never fail -- it is the whole
    # point of owner-superset vs must-agree. Without this case a mutation to must-agree
    # (also failing on owner - dup) would pass every other committed test.
    rc, msg = fid_rev("Owner,Objects\nD1,\"X, Y, Z\"\n", "Object,Owner Of It\nX,D1\nY,D1\n", base_rev)
    check(rc == 0 and "source fidelity passed" in msg and "absent from the duplicate" in msg,
          "FID-REV owner holds edges the duplicate omits -> exit 0 + reported", msg)

    must_fail("FID-REV new undeclared reverse drift",
              *fid_rev(OWN_REV, "Object,Owner Of It\nX,D1\nW,D1\n", base_rev),
              "NEW drift")

    allow_rev = dict(base_rev, allowlist=[{"owner_key": "D1", "dup_subject": "W"}])
    rc, msg = fid_rev(OWN_REV, "Object,Owner Of It\nX,D1\nW,D1\n", allow_rev)
    check(rc == 0 and "source fidelity passed" in msg,
          "FID-REV allowlisted reverse drift -> exit 0", msg)

    must_fail("FID-REV pointer names a non-existent owner",
              *fid_rev(OWN_REV, "Object,Owner Of It\nX,D9\n", base_rev),
              "is not a value of")

    must_fail("FID-REV owner missing its key column",
              *fid_rev("Objects\n\"X\"\n", "Object,Owner Of It\nX,D1\n", base_rev),
              "missing column 'Owner'")

    must_fail("FID-REV duplicate missing its pointer column",
              *fid_rev(OWN_REV, "Object\nX\n", base_rev),
              "missing duplicate column 'Owner Of It'")


print(f"\nRESULT: {ran} cases,", "ALL PASS" if not fails else f"{len(fails)} FAILURE(S)")
if ran < FLOOR:  # fail closed: a harness that silently ran few cases is not a pass
    print(f"ERROR: only {ran} cases ran; expected at least {FLOOR}", file=sys.stderr)
    sys.exit(1)
sys.exit(1 if fails else 0)
