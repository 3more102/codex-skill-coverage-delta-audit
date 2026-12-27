# Coverage Delta Audit — Codex skill

A read-only local coverage.py JSON audit for **aligned source**. It flags losses even when overall coverage rises, separates statement and branch arcs, and preserves exact denominators. It is not a general cross-revision source mapper.

## Installation and use

Copy the bundled folder `.agents/skills/coverage-delta-audit` into your project under `.agents/skills/`, or into `$HOME/.agents/skills/` for personal use. In Codex, invoke `$coverage-delta-audit` and identify two report files. No dependencies other than Python 3.9+ for the helper.

Standalone from this repository:

```sh
python3 .agents/skills/coverage-delta-audit/scripts/audit.py examples/baseline.json examples/candidate.json --aligned-source
```

The included synthetic example has greater overall line coverage but loses line 2 and the branch arc [1,3]. Its exit code is 1. The example intentionally uses synthetic normalized JSON, not measurements of a real project. The caller must verify the same source mapping/revision, Python environment, coverage configuration, measurement mode, include/omit/report context filters and file keys before using `--aligned-source`. This flag is a declaration, not independent authentication.

For your own trusted environment, create both reports using the same coverage configuration and unchanged measured source (e.g. `coverage run --branch -m unittest discover` then `coverage json -o baseline.json`; repeat for the candidate test run and output `candidate.json`). Never combine different revision/source mappings merely because line IDs coincide. Branch destination negative integers represent exit markers and are kept as reported.

## Interpretation and scope

- Exit 0: no observed lost covered identity, not a correctness certification.
- Exit 1: loss of one or more previously covered line/branch identities, even if net coverage increases.
- Exit 2: malformed/unsupported/contradictory report, or I/O failure.
- Exit 3: alignment not declared, opportunity sets/file keys/tool version or mode changed, or no measured opportunities.

The JSON output uses exact rational percentage strings (not approximate floating-point values), and null for zero opportunities or unmeasured branches. Inputs must be explicit local regular files, each at most 8 MiB, 2,000 files, and 500,000 total identities per report. Supports coverage.py 7.x JSON formats 2 and 3 with consistent top-level line/arc arrays and summary counts. Excluded executed lines are ignored in statement coverage. If an exporter or plugin includes additional executed nonstatement identities inconsistent with summary counts, the tool refuses the report rather than guessing. The helper ignores rounded input percentages when computing exact results and does not audit function/class-specific subdivisions or contexts; the caller must establish comparable context selection. It never accesses source paths or modifies files. Do not publish actual coverage reports or path names without permission.

## Native verification

```sh
python3 -m unittest discover -s tests -v
```

Test fixtures are original synthetic examples; the helper tests actual subprocess entrypoints and report validation. The coverage.py generator and live Codex invocation were not exercised in this environment.

References: [Codex skill guidance](https://developers.openai.com/blog/eval-skills), [coverage.py JSON reporting](https://coverage.readthedocs.io/en/latest/commands/cmd_json.html), [branch measurement](https://coverage.readthedocs.io/en/latest/branch.html), and [coverage.py reporter schema](https://github.com/coveragepy/coveragepy/blob/main/coverage/jsonreport.py).
