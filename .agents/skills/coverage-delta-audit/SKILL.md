---
name: coverage-delta-audit
description: Audit two local coverage.py JSON reports for lost and gained statement lines and branch arcs, using exact counts and equal opportunity identities. Use when reviewing test coverage regressions or apparently improved coverage percentages; do not use to compare changed source locations without alignment evidence.
---

# Coverage delta audit

1. Identify the baseline and candidate coverage.py JSON files. Ask for the intended comparison scope and verify that source revisions/line identities, Python environment, coverage configuration, collection mode, and report filters match. Do not infer source alignment from matching line numbers alone. If this evidence is unavailable, report that a comparison is not established.
2. For a verified aligned-source comparison, call the local helper from the skill folder:

   ```sh
   python3 scripts/audit.py BASELINE.json CANDIDATE.json --aligned-source
   ```

   Otherwise omit the flag; the helper returns a non-comparable result. It reads only the two chosen reports. Never rewrite evidence to force alignment.
3. Inspect the exit code and JSON: 0 means no previously covered identity was lost; 1 means at least one was lost; 2 means invalid evidence; 3 means not comparable or no measured opportunities. Any loss is review-worthy even if gains raise the percentage.
4. Report line and branch counts separately, the denominators, exact percentage-point changes, and affected lost/gained identities. Rational percentages are exact: `200/3` means 66⅔%. A null metric/percentage means unmeasured/no opportunities, not 0%.
5. Explain limitations: the comparison is conditional on caller-declared alignment. Coverage.py evidence is not proof of test quality, behavior, or correctness. Do not expose local paths outside the authorized context.

The helper supports coverage.py 7 JSON format 2 or 3, requires consistent file and aggregate counts, and deliberately rejects changed evidence identities or incompatible report modes. It does not execute tests or read source files.
