"""Draft a state <-> CCSS math crosswalk (xlsx) from the Learning Commons Knowledge Graph, with review flags.

Usage: python3 crosswalk/build_crosswalk.py <nodes.jsonl> <relationships.jsonl> <jurisdiction> <framework-id> <prefix> <out.xlsx>
  prefix: short state label used in column names, e.g. OH
"""
import collections
import json
import re
import sys
from difflib import SequenceMatcher

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.table import Table, TableStyleInfo

NODES, RELS, JUR, FW, ST, OUT = sys.argv[1:7]
GRADES = ["K", "1", "2", "3", "4", "5", "6", "7", "8", "HS"]
BAND = {"K": "K-2", "1": "K-2", "2": "K-2", "3": "3-5", "4": "3-5", "5": "3-5", "6": "6-8", "7": "6-8", "8": "6-8", "HS": "HS"}

items = {}
fw_name = ""
for line in open(NODES):
    d = json.loads(line)
    p = d["properties"]
    if d["identifier"] == FW:
        fw_name = p.get("name", "")
    if d["labels"][0] == "StandardsFrameworkItem" and p.get("academicSubject") == "Mathematics" \
            and p.get("jurisdiction") in (JUR, "Multi-State"):
        items[d["identifier"]] = p
parent, links = {}, []
for line in open(RELS):
    d = json.loads(line)
    s, t = d["source_identifier"], d["target_identifier"]
    if d["label"] == "hasChild" and t in items:
        parent[t] = s
    elif d["label"] == "hasStandardAlignment" and s in items and t in items:
        links.append((s, t, d["properties"]))


def root(i):
    seen = set()
    while i in parent and i not in seen:
        seen.add(i)
        i = parent[i]
    return i


def is_std(p):
    """Content standards only: skip Standards for Mathematical Practice (MP1-MP8, incl. grade-level K.MP1)."""
    code = str(p.get("statementCode") or "")
    return p.get("normalizedStatementType") == "Standard" and code and not re.search(r"(^|\.)MP\d", code)


state = {k: p for k, p in items.items() if p["jurisdiction"] == JUR and root(k) == FW and is_std(p)}
ccss = {k: p for k, p in items.items() if p["jurisdiction"] == "Multi-State" and is_std(p)}


def grade(p):
    gs = json.loads(p.get("gradeLevel") or "[]")
    return "HS" if any(g in ("9", "10", "11", "12") for g in gs) else (gs[0] if gs else "")


def ccss_code(p):
    """Sheet style: 6.RP.A.3a -> 6.RP.A.3.a stays; HSN-RN.A.1 -> HS.N.RN.A.1"""
    c = p["statementCode"]
    m = re.match(r"^HS([NAFGS])-(.*)$", c)
    return f"HS.{m.group(1)}.{m.group(2)}" if m else c


norm = lambda t: re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", str(t).lower())).strip()
sim = lambda a, b: SequenceMatcher(None, norm(a), norm(b)).ratio()
has_sub = lambda code: bool(re.search(r"\.[a-z]$", code))

# Keep every KG link. Weak overlap (< 0.5) is kept too: checked against a manual Ohio crosswalk, most weak
# links were pairs analysts rated Partial Match 2, so they're labelled that way rather than dropped.
by_ccss = collections.defaultdict(list)
linked_state = set()
for s, t, props in links:
    if s in state and t in ccss:
        by_ccss[t].append((s, props))
        linked_state.add(s)

# State standards by code, to suggest same-code matches where the KG has no link.
state_by_code = {p["statementCode"]: k for k, p in state.items()}

rows = []
suggested_state = set()


def order_key(code):
    parts = re.split(r"[.\-]", code.replace("HS.", "HS-"))
    g = parts[0]
    gi = GRADES.index(g) if g in GRADES else (9 if g.startswith("HS") else 99)
    return [gi] + [(0, int(x)) if x.isdigit() else (1, x) for x in parts[1:]]


for cid, cp in sorted(ccss.items(), key=lambda kv: order_key(ccss_code(kv[1]))):
    g = grade(cp)
    base = {"band": BAND.get(g, "HS"), "cg": g, "cc": ccss_code(cp), "cd": cp.get("description", "")}
    pairs = sorted(by_ccss.get(cid, []), key=lambda x: -float(x[1]["jaccard"]))
    if not pairs:
        # No KG link: suggest the state standard with the CCSS short code (e.g. 3.MD.4 for 3.MD.B.4), if any.
        alt = cp.get("alternateStatementCode") or ""
        sk = state_by_code.get(alt) or state_by_code.get(re.sub(r"^HS[NAFGS]-", "", alt))
        if sk:
            sp = state[sk]
            suggested_state.add(sk)
            w = sim(cp.get("description", ""), sp.get("description", ""))
            rows.append({**base, "sd": sp.get("description", ""), "sn": sp["statementCode"], "sg": grade(sp),
                         "jac": None, "lc": "", "sim": w,
                         "draft": "Strong Match" if w >= 0.9 else "Partial Match 1",
                         "review": "Yes", "why": "No KG link; suggested by matching code" + ("" if w >= 0.9 else ", wording differs")})
        else:
            rows.append({**base, "sd": "", "sn": "", "sg": "", "jac": None, "lc": "", "sim": None,
                         "draft": "No Match", "review": "Yes", "why": "No KG link and no same-code state standard"})
        continue
    for sk, props in pairs:
        sp = state[sk]
        j = float(props["jaccard"])
        w = sim(cp.get("description", ""), sp.get("description", ""))
        why = []
        if j < 0.5:
            draft = "Partial Match 2"
            why.append(f"weak overlap: only {props['sharedLCCount']} shared learning components")
        elif j < 1:
            draft = "Partial Match 1"
            why.append("skills only partly overlap")
        elif w >= 0.9:
            draft = "Strong Match"
        else:
            draft = "Partial Match 1"
            why.append("wording differs")
        if has_sub(base["cc"]) != has_sub(sp["statementCode"]):
            why.append("standard vs sub-standard")
        if len(pairs) > 1:
            why.append(f"one of {len(pairs)} {ST} standards linked")
        rows.append({**base, "sd": sp.get("description", ""), "sn": sp["statementCode"], "sg": grade(sp),
                     "jac": j, "lc": f"{props['sharedLCCount']} shared ({ST} {props['stateLCCount']}, CCSS {props['ccssLCCount']})",
                     "sim": w, "draft": draft, "review": "Yes" if why or draft != "Strong Match" else "No",
                     "why": "; ".join(why)})

# State standards with no CCSS counterpart at all.
for sk, sp in sorted(state.items(), key=lambda kv: order_key(kv[1]["statementCode"])):
    if sk in linked_state or sk in suggested_state:
        continue
    g = grade(sp)
    rows.append({"band": BAND.get(g, "HS"), "cg": "", "cc": "", "cd": "", "sd": sp.get("description", ""),
                 "sn": sp["statementCode"], "sg": g, "jac": None, "lc": "", "sim": None,
                 "draft": "No Match", "review": "Yes", "why": f"{ST} standard with no KG link to CCSS"})

# --- Workbook
wb = openpyxl.Workbook()
summary = wb.active
summary.title = "About"
cols = [("CCSS.Grade", "cg", 9), ("CCSS.Number", "cc", 14), ("CCSS.Description", "cd", 60),
        (f"{ST}.Description", "sd", 60), (f"{ST}.Number", "sn", 12), (f"{ST}.Grade", "sg", 9),
        ("Draft.Resolution", "draft", 16), ("Needs.Review", "review", 12), ("Review.Reason", "why", 40),
        ("KG.Overlap", "jac", 11), ("KG.Learning.Components", "lc", 26), ("Wording.Similarity", "sim", 12),
        ("Analyst.Resolution", None, 18), ("Notes", None, 30)]
DRAFTS = ["Strong Match", "Partial Match 1", "Partial Match 2", "No Match"]
fills = {"Strong Match": "D9EEDD", "Partial Match 1": "FBECC5", "Partial Match 2": "F8D6D2", "No Match": "ECEBE6"}
for band in ["K-2", "3-5", "6-8", "HS"]:
    ws = wb.create_sheet(band)
    ws.append([c[0] for c in cols])
    for r in [r for r in rows if r["band"] == band]:
        ws.append([(round(r[k], 2) if isinstance(r[k], float) else r[k]) if k else "" for _, k, _ in cols])
        ws.cell(ws.max_row, 7).fill = PatternFill("solid", fgColor=fills.get(r["draft"], "FFFFFF"))
    for i, (_, _, w) in enumerate(cols, 1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = w
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "C2"
    ref = f"A1:{openpyxl.utils.get_column_letter(len(cols))}{ws.max_row}"
    t = Table(displayName=f"T{band.replace('-', '_')}", ref=ref)
    t.tableStyleInfo = TableStyleInfo(name="TableStyleLight9", showRowStripes=True)
    ws.add_table(t)

cnt = collections.Counter((r["band"], r["draft"]) for r in rows)
rev = collections.Counter(r["band"] for r in rows if r["review"] == "Yes")
summary["A1"] = f"CCSS ↔ {ST} math crosswalk (draft from the Learning Commons Knowledge Graph)"
summary["A1"].font = Font(bold=True, size=14)
lines = [
    f"{ST} standards: {fw_name} ({len(state)} content standards). CCSS: Common Core State Standards for Math ({len(ccss)} content standards; Mathematical Practices not included).",
    "Source: Learning Commons Knowledge Graph v1.17.0 (CC BY 4.0). Links come from overlapping learning components, not wording.",
    "",
    "How the draft resolution is set:",
    "  Strong Match: KG overlap 1.0 and wording similarity ≥ 0.90.",
    "  Partial Match 1: KG overlap 1.0 but wording differs (similarity < 0.90), or overlap 0.5–0.99.",
    "  Partial Match 2: KG overlap below 0.5 (few shared skills).",
    "  No Match: no KG link. Where a same-code state standard exists, it's suggested instead and flagged for review.",
    "Checked against a manual Ohio crosswalk (461 linked pairs), these drafts matched the analysts' Strong vs Partial call 92% of the time.",
    "",
    "Needs.Review = Yes for anything that isn't a clean Strong Match, plus standard vs sub-standard pairs and one-to-many links.",
    "Analyst.Resolution and Notes are left blank for your team.",
    "In the New Jersey check, the KG pairings matched analyst pairings ~95% of the time, but KG overlap could not tell Strong from Partial;",
    "the wording-similarity column is there to catch those differences. Treat every draft resolution as a starting point.",
    "",
    "Rows by tab and draft resolution:",
]
for i, l in enumerate(lines, 3):
    summary.cell(i, 1, l)
r0 = 3 + len(lines)
summary.cell(r0, 1, "Tab").font = Font(bold=True)
for j, h in enumerate(DRAFTS + ["Total rows", "Needs review"], 2):
    summary.cell(r0, j, h).font = Font(bold=True)
for i, band in enumerate(["K-2", "3-5", "6-8", "HS"], r0 + 1):
    summary.cell(i, 1, band)
    vals = [cnt[(band, d)] for d in DRAFTS]
    for j, v in enumerate(vals + [sum(vals), rev[band]], 2):
        summary.cell(i, j, v)
summary.column_dimensions["A"].width = 18
for col in "BCDEFG":
    summary.column_dimensions[col].width = 14
wb.save(OUT)

print(f"rows={len(rows)}")
for band in ["K-2", "3-5", "6-8", "HS"]:
    print(band, {d: cnt[(band, d)] for d in DRAFTS}, "review:", rev[band])
print("total review:", sum(rev.values()), "| suggested by code:", len(suggested_state))
print("wrote", OUT)
