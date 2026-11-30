#!/usr/bin/env python3
"""List the Knowledge Graph's standards frameworks for a subject, with their IDs and Common Core crosswalk coverage.

Usage: python3 crosswalk/list_frameworks.py <nodes.jsonl> <relationships.jsonl> [subject] [state]
  subject defaults to Mathematics; state filters by jurisdiction (e.g. Ohio).
"""
import collections
import json
import sys

NODES, RELS = sys.argv[1:3]
SUBJECT = sys.argv[3] if len(sys.argv) > 3 else "Mathematics"
STATE = sys.argv[4] if len(sys.argv) > 4 else None

frameworks, items = {}, {}
for line in open(NODES):
    d = json.loads(line)
    p = d["properties"]
    if p.get("academicSubject") != SUBJECT:
        continue
    if d["labels"][0] == "StandardsFramework":
        frameworks[d["identifier"]] = p
    elif d["labels"][0] == "StandardsFrameworkItem":
        items[d["identifier"]] = p

parent, linked = {}, collections.Counter()
for line in open(RELS):
    d = json.loads(line)
    if d["label"] == "hasChild" and d["target_identifier"] in items:
        parent[d["target_identifier"]] = d["source_identifier"]
    elif d["label"] == "hasStandardAlignment" and d["source_identifier"] in items:
        linked[d["source_identifier"]] += 1


def root(i):
    seen = set()
    while i in parent and i not in seen:
        seen.add(i)
        i = parent[i]
    return i


per = collections.defaultdict(lambda: [0, 0, 0])  # standards, standards with a link, links
for k, p in items.items():
    if p.get("normalizedStatementType") != "Standard":
        continue
    r = per[root(k)]
    r[0] += 1
    r[1] += 1 if linked[k] else 0
    r[2] += linked[k]

print(f"{'State':16} {'Status':9} {'Standards':>9} {'Linked':>7} {'Links':>6}  Framework id                          Name")
for fid, p in sorted(frameworks.items(), key=lambda kv: (kv[1].get("jurisdiction") or "", kv[1].get("name") or "")):
    if STATE and p.get("jurisdiction") != STATE:
        continue
    n, l, links = per[fid]
    print(f"{str(p.get('jurisdiction'))[:16]:16} {str(p.get('adoptionStatus'))[:9]:9} {n:9} {l:7} {links:6}  {fid}  {p.get('name')}")
