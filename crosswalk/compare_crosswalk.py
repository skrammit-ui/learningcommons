"""Compare a manual state <-> CCSS math crosswalk (xlsx) with the Knowledge Graph's hasStandardAlignment edges.

Usage: python3 crosswalk/compare_crosswalk.py <xlsx> <nodes.jsonl> <relationships.jsonl> <jurisdiction> <framework-id> <out.xlsx>

Sheet layout (each tab): CCSS.Grade, CCSS.Number, CCSS.Description, <ST>.Description, <ST>.Number, <ST>.Grade,
Analyst.Resolution, TFP Notes. One row per CCSS <-> state pair (many-to-many allowed).
"""
import collections
import json
import re
import sys
from difflib import SequenceMatcher

import openpyxl
from openpyxl.styles import Alignment, Font

XLSX, NODES, RELS, JUR, FW, OUT = sys.argv[1:7]


def canon(code):
    c = re.sub(r"\s+", "", str(code or ""))
    c = re.sub(r"^HS\.", "", c)
    c = re.sub(r"^HS([NAFGS])-", r"\1.", c)
    c = re.sub(r"(\d)\.?([a-z])$", r"\1.\2", c)
    return c


norm = lambda t: re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", str(t).lower())).strip()

# --- Knowledge Graph
items = {}
for line in open(NODES):
    d = json.loads(line)
    if d["labels"][0] != "StandardsFrameworkItem":
        continue
    p = d["properties"]
    if p.get("academicSubject") == "Mathematics" and p.get("jurisdiction") in (JUR, "Multi-State"):
        items[d["identifier"]] = p
parent, edges_raw = {}, []
for line in open(RELS):
    d = json.loads(line)
    s, t = d["source_identifier"], d["target_identifier"]
    if d["label"] == "hasChild" and t in items:
        parent[t] = s
    elif d["label"] == "hasStandardAlignment" and s in items and t in items:
        edges_raw.append((s, t, d["properties"]))


def root(i):
    seen = set()
    while i in parent and i not in seen:
        seen.add(i)
        i = parent[i]
    return i


state = {k: p for k, p in items.items() if p["jurisdiction"] == JUR and root(k) == FW}
ccss = {k: p for k, p in items.items() if p["jurisdiction"] == "Multi-State"}
st_by = {canon(p.get("statementCode")): k for k, p in state.items() if p.get("statementCode")}
cc_by = {canon(p.get("statementCode")): k for k, p in ccss.items() if p.get("statementCode")}
code_of = {k: canon(p.get("statementCode")) for k, p in items.items()}
edges = collections.defaultdict(dict)  # state code -> {ccss code: props}
for s, t, props in edges_raw:
    if s in state and t in ccss:
        edges[code_of[s]][code_of[t]] = props
st_desc = [(code_of[k], norm(p.get("description", ""))) for k, p in state.items() if p.get("statementCode")]
# Standard wording from the KG, for rows where the sheet has none and for KG-only links.
cc_text = {code_of[k]: p.get("description", "") for k, p in ccss.items()}
st_text = {code_of[k]: p.get("description", "") for k, p in state.items()}

# --- Manual crosswalk
wb = openpyxl.load_workbook(XLSX, data_only=True)
rows = []
for ws in wb.worksheets:
    if ws.max_column < 7:
        continue  # notes tab
    for i, r in enumerate(ws.iter_rows(values_only=True)):
        r = tuple(r) + (None,) * 9
        if i == 0 or not any(r[:7]):
            continue
        cg, cc, cd, sd, sn, sg, res = r[:7]
        rows.append({"sheet": ws.title, "ccss": canon(cc), "st": canon(sn), "st_desc": str(sd or ""), "cc_desc": str(cd or ""),
                     "res": str(res or "").strip(), "notes": str(r[7] or "") if len(r) > 7 else ""})


def rating(res):
    r = res.lower()
    if r.startswith("strong"):
        return "Strong"
    if r.startswith("partial match 2"):
        return "Partial 2"
    if r.startswith("partial"):
        return "Partial 1"
    return "No Match"


def kg_code_for(desc):
    d = norm(desc)[:200]
    if not d:
        return None, 0
    best = max(st_desc, key=lambda x: SequenceMatcher(None, d, x[1][:200]).ratio())
    return best[0], SequenceMatcher(None, d, best[1][:200]).ratio()


out = []
for row in rows:
    st, cc = row["st"], row["ccss"]
    row["kg_st"] = ""
    if st and st not in st_by:
        code, score = kg_code_for(row["st_desc"])
        if code and score >= 0.6:
            row["kg_st"] = f"{code} (text match {score:.2f})"
            st = code
    kg = edges.get(st, {})
    pair = kg.get(cc) if (st and cc) else None
    if not st or not cc:
        if st:
            status = "KG links it to CCSS anyway" if kg else "KG agrees: no CCSS counterpart"
        else:
            back = [n for n, m in edges.items() if cc in m]
            row["kg_back"] = ", ".join(f"{n} ({float(edges[n][cc]['jaccard']):.2f})" for n in sorted(back))
            status = "KG links a state standard to it" if back else "KG agrees: no state counterpart"
    elif st not in st_by:
        status = "State code not in KG"
    elif cc not in cc_by:
        status = "CCSS code not in KG"
    elif pair:
        status = "Same pair in KG"
    elif kg:
        status = "KG links state code to other CCSS"
    else:
        status = "No KG link for this state standard"
    wsim = SequenceMatcher(None, norm(row["cc_desc"]), norm(row["st_desc"])).ratio() if pair else None
    draft = None
    if pair:
        jj = float(pair["jaccard"])
        draft = "Strong" if jj == 1 and wsim >= 0.9 else "Partial 2" if jj < 0.5 else "Partial 1"
    other_cc = ""
    if status == "KG links state code to other CCSS":
        other_cc = "\n".join(f"{c} ({float(p['jaccard']):.2f}): {cc_text.get(c, '')}" for c, p in sorted(kg.items()))
    out.append({**row, "rating": rating(row["res"]), "status": status, "wsim": wsim, "draft": draft,
                "cc_text": row["cc_desc"] or cc_text.get(cc, ""), "st_text": row["st_desc"] or st_text.get(st, ""),
                "other_cc": other_cc,
                "jaccard": float(pair["jaccard"]) if pair else None,
                "kg_targets": ", ".join(f"{c} ({float(p['jaccard']):.2f})" for c, p in sorted(kg.items())),
                "kg_back": row.get("kg_back", "")})

# --- Summary
print(f"{JUR}: {len(out)} rows; KG state standards with a link: {len(edges)}; KG links: {sum(len(m) for m in edges.values())}")
order = ["Strong", "Partial 1", "Partial 2", "No Match"]
for rt in order:
    sub = [o for o in out if o["rating"] == rt]
    if not sub:
        continue
    print(f"\n{rt} ({len(sub)})")
    for st, v in collections.Counter(o["status"] for o in sub).most_common():
        print(f"   {v:4}  {st}")
    js = sorted(o["jaccard"] for o in sub if o["jaccard"] is not None)
    if js:
        print(f"   overlap of matched pairs: median {js[len(js)//2]:.2f}, =1.0 {sum(j == 1 for j in js)}, "
              f">=0.5 {sum(j >= .5 for j in js)}, <0.5 {sum(j < .5 for j in js)} of {len(js)}")
conf = collections.Counter((o["rating"], o["draft"]) for o in out if o["draft"])
print("\nDraft rating (KG overlap + wording) vs analyst rating, for pairs the KG links:")
print(f"   {'analyst':10} {'draft Strong':>13} {'draft Partial 1':>16} {'draft Partial 2':>16}")
for rt in ("Strong", "Partial 1", "Partial 2"):
    print(f"   {rt:10} {conf[(rt, 'Strong')]:13} {conf[(rt, 'Partial 1')]:16} {conf[(rt, 'Partial 2')]:16}")
tot = sum(conf.values())
exact = sum(conf[(r, r)] for r in ("Strong", "Partial 1", "Partial 2"))
sp = sum(v for (a, d), v in conf.items() if (a == "Strong") == (d == "Strong"))
print(f"   same rating: {exact}/{tot} ({100 * exact / tot:.0f}%); same Strong-vs-Partial call: {sp}/{tot} ({100 * sp / tot:.0f}%)")
manual_pairs = {((o["kg_st"].split(" ")[0] if o["kg_st"] else o["st"]), o["ccss"]) for o in out}
extra = [(n, c, float(p["jaccard"])) for n, m in edges.items() for c, p in m.items() if (n, c) not in manual_pairs]
print(f"\nKG links not in the manual crosswalk: {len(extra)} (overlap >=0.5: {sum(j >= .5 for _, _, j in extra)})")
print("state codes not found, matched by wording:", sum(1 for o in out if o["kg_st"]))

# --- Detail workbook
wbo = openpyxl.Workbook()
ws = wbo.active
ws.title = "Comparison"
# (key, header, width); wide columns hold standard wording and wrap.
layout = [
    ("sheet", "Grade band", 9), ("ccss", "CCSS code", 13), ("cc_text", "CCSS standard", 55),
    ("st", f"{JUR} code (sheet)", 13), ("st_text", f"{JUR} standard", 55), ("kg_st", f"{JUR} code in KG (if different)", 16),
    ("res", "Analyst resolution", 16), ("rating", "Rating", 10), ("status", "Knowledge Graph result", 26),
    ("jaccard", "KG overlap (jaccard)", 11), ("wsim", "Wording similarity", 11), ("draft", "Draft rating (KG + wording)", 13),
    ("other_cc", "CCSS standard(s) the KG links instead", 55), ("kg_targets", f"All KG links for this {JUR} code", 26),
    ("kg_back", f"KG {JUR} standards linked to this CCSS", 22), ("notes", "TFP notes", 40),
]
ws.append([h for _, h, _ in layout])
for o in out:
    ws.append([round(o[k], 2) if isinstance(o[k], float) else o[k] for k, _, _ in layout])
ws2 = wbo.create_sheet("KG-only links")
layout2 = [(f"{JUR} code", 13), (f"{JUR} standard", 55), ("CCSS code", 13), ("CCSS standard", 55),
           ("KG overlap (jaccard)", 11), ("Wording similarity", 11), (f"{JUR} code used in the sheet?", 18)]
ws2.append([h for h, _ in layout2])
sheet_st = {(o["kg_st"].split(" ")[0] if o["kg_st"] else o["st"]) for o in out}
for n, c, j in sorted(extra):
    a, b = st_text.get(n, ""), cc_text.get(c, "")
    ws2.append([n, a, c, b, round(j, 2), round(SequenceMatcher(None, norm(a), norm(b)).ratio(), 2),
                "Yes, paired with other CCSS" if n in sheet_st else "No"])
for w, widths in ((ws, [x for _, _, x in layout]), (ws2, [x for _, x in layout2])):
    w.freeze_panes = "C2"
    for i, width in enumerate(widths, 1):
        w.column_dimensions[openpyxl.utils.get_column_letter(i)].width = width
    for cell in w[1]:
        cell.font = Font(bold=True)
    for row in w.iter_rows():
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    w.auto_filter.ref = w.dimensions
wbo.save(OUT)
print("wrote", OUT)
