# State ↔ Common Core crosswalk tools

Scripts that use the Learning Commons Knowledge Graph to **draft** a state-to-CCSS crosswalk and to **check** an existing manual crosswalk against it. Everything runs locally on the Knowledge Graph export files, using Python 3 and `openpyxl`.

## Get the Knowledge Graph data

```bash
curl -O https://cdn.learningcommons.org/knowledge-graph/v1.17.0/exports/nodes.jsonl
curl -O https://cdn.learningcommons.org/knowledge-graph/v1.17.0/exports/relationships.jsonl
```

## 1. Find a state's framework ID

```bash
python3 crosswalk/list_frameworks.py nodes.jsonl relationships.jsonl Mathematics Ohio
```

This lists each framework with its adoption status, number of standards, how many have a Common Core link, and its ID. Some states have more than one version (e.g. retired, draft or pending), so pick the one your team uses. A state with no links (for math in v1.17.0: Indiana, Minnesota, Nebraska) can't be crosswalked from the Knowledge Graph.

## 2. Draft a crosswalk

```bash
python3 crosswalk/build_crosswalk.py nodes.jsonl relationships.jsonl Ohio 73d5f9b0-5d96-53ae-8112-6a37071f50e4 OH CCSS-OH-Math-Crosswalk.xlsx
```

Arguments: `<nodes> <relationships> <jurisdiction> <framework-id> <state label> <output.xlsx>`.

The output has an About tab plus K-2, 3-5, 6-8 and HS tabs, using the same columns as the team's manual crosswalks. Each tab adds:

- **Draft.Resolution**:
  - **Strong Match:** Knowledge Graph overlap 1.0 and wording similarity ≥ 0.90.
  - **Partial Match 1:** overlap 1.0 with different wording, or overlap 0.5–0.99.
  - **Partial Match 2:** overlap below 0.5.
  - **No Match:** no Knowledge Graph link. Where a state standard has the same short code, it's suggested instead and flagged.
- **Needs.Review** and **Review.Reason**: anything other than a clean Strong Match; standard vs sub-standard pairs; one CCSS standard linked to several state standards.
- **KG.Overlap**, **KG.Learning.Components** and **Wording.Similarity**: the evidence behind each draft.
- Blank **Analyst.Resolution** and **Notes** columns for the team.

Common Core's Standards for Mathematical Practice are left out.

## 3. Check a manual crosswalk against the Knowledge Graph

```bash
python3 crosswalk/compare_crosswalk.py OH_Math_-_Final.xlsx nodes.jsonl relationships.jsonl Ohio 73d5f9b0-5d96-53ae-8112-6a37071f50e4 OH-vs-KG.xlsx
```

**Input:** each tab has `CCSS.Grade, CCSS.Number, CCSS.Description, <ST>.Description, <ST>.Number, <ST>.Grade, Analyst.Resolution, TFP Notes`, one row per pair. Many-to-many pairs are allowed, and tabs with fewer columns, like a notes tab, are skipped.

**What it reports:**
- for each row, whether the Knowledge Graph has the same pair, a different pair, or no link;
- state codes the sheet has wrong, found by matching the standard's wording;
- how the draft rating compares with the analyst's rating.

**Output:** a review workbook with one row per sheet row, plus a tab of links that only the Knowledge Graph has. Both tabs show the CCSS and state standard wording next to the codes. Where the Knowledge Graph links a state standard to a different CCSS standard, that standard's wording is shown too.

## What we've learned so far (math, Knowledge Graph v1.17.0)

| State | Manual rows | Same pairing in the Knowledge Graph | Notes |
|---|---|---|---|
| New Jersey | 474 | Strong 96%, Partial 90% | Found 13 NJ code errors in the manual sheet. Overlap scored almost every Partial as 1.0. |
| Ohio | 524 | Strong 96%, Partial 1 92%, Partial 2 65% | Draft ratings matched the analyst's rating 89% of the time, and the Strong vs Partial call 92%. |
| Indiana | 656 | — | No Knowledge Graph links or learning components for Indiana, so it can't be compared. |

- **Pairings:** the Knowledge Graph is reliable for finding pairs where it has links.
- **Ratings:** the overlap score alone can't separate Strong from Partial; adding the wording-similarity check gets close.
- **Partial Match 2:** weak overlap (below 0.5) mostly corresponds to the analysts' Partial Match 2, so weak links are kept, not dropped.
- **Analysts:** still review flagged rows, gaps (no link), and states with fewer links.

ELA coverage is much thinner. Learning components exist only for K–2, and only 12 jurisdictions have ELA crosswalk links.
