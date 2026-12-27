#!/usr/bin/env python3
"""Read-only coverage.py JSON comparison for explicitly aligned source."""
import argparse
import json
import math
import os
from pathlib import Path
import stat
import sys
from fractions import Fraction

MAX_BYTES = 8 * 1024 * 1024
MAX_FILES = 2000
MAX_ITEMS = 500_000
MAX_LINE = 10_000_000


class EvidenceError(Exception):
    pass


def require(condition, message):
    if not condition:
        raise EvidenceError(message)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate JSON key")
        result[key] = value
    return result


def number(value):
    x = float(value)
    require(math.isfinite(x), "non-finite JSON number")
    return x


def reject_constant(_):
    raise EvidenceError("non-finite JSON constant")


def load(path):
    require(not path.is_symlink(), "input must be a regular non-symlink file")
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0)
                 | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(fd, "rb") as f:
        info = os.fstat(f.fileno())
        require(stat.S_ISREG(info.st_mode), "input must be regular")
        require(info.st_size <= MAX_BYTES, "input exceeds byte limit")
        data = f.read(MAX_BYTES + 1)
        require(len(data) <= MAX_BYTES, "input exceeds byte limit")
    return json.loads(data.decode("utf-8"), object_pairs_hook=unique_object,
                      parse_float=number, parse_constant=reject_constant)


def obj(value, field):
    require(isinstance(value, dict), "expected object: " + field)
    return value


def count(summary, field, expected):
    value = summary.get(field)
    require(type(value) is int and value == expected,
            "inconsistent summary count: " + field)


def identity_list(value, arcs, field):
    require(isinstance(value, list) and len(value) <= MAX_ITEMS,
            "missing or oversized list: " + field)
    result = set()
    for item in value:
        if arcs:
            require(isinstance(item, list) and len(item) == 2 and
                    all(type(n) is int and 0 < abs(n) <= MAX_LINE for n in item),
                    "invalid branch arc: " + field)
            key = tuple(item)
            require(key[0] > 0, "invalid branch source: " + field)
        else:
            require(type(item) is int and 0 < item <= MAX_LINE,
                    "invalid line identity: " + field)
            key = item
        require(key not in result, "duplicate identity: " + field)
        result.add(key)
    return result


def validate_summary(summary, metrics, branches):
    summary = obj(summary, "summary")
    for name, value in metrics.items():
        count(summary, name, value)
    for name, value in summary.items():
        if name.startswith("percent_") and not name.endswith("_display"):
            require(type(value) in (int, float) and 0 <= value <= 100,
                    "invalid reported percentage")
    if not branches:
        require(not any(k in summary for k in ("num_branches",
                        "covered_branches", "missing_branches",
                        "num_partial_branches")), "branch counts in line-only report")


def parse_report(report):
    report = obj(report, "report")
    meta = obj(report.get("meta"), "meta")
    version = meta.get("version")
    fmt = meta.get("format")
    branch = meta.get("branch_coverage")
    require(isinstance(version, str) and 0 < len(version) <= 100
            and version.startswith("7."), "unsupported coverage.py version")
    require(type(fmt) is int and fmt in (2, 3), "unsupported JSON format")
    require(type(branch) is bool, "missing explicit branch_coverage")
    files = obj(report.get("files"), "files")
    require(len(files) <= MAX_FILES, "too many file records")
    totals = {"covered_lines": 0, "num_statements": 0,
              "missing_lines": 0, "excluded_lines": 0}
    if branch:
        totals.update(num_branches=0, covered_branches=0, missing_branches=0)
    parsed = {}
    budget = 0
    for path, file in files.items():
        require(isinstance(path, str) and 0 < len(path) <= 1024
                and not any(ord(c) < 32 for c in path), "invalid file key")
        file = obj(file, "file")
        summary = obj(file.get("summary"), "file summary")
        executed = identity_list(file.get("executed_lines"), False, "executed_lines")
        missing = identity_list(file.get("missing_lines"), False, "missing_lines")
        excluded = identity_list(file.get("excluded_lines"), False, "excluded_lines")
        # Coverage.py may record executions of excluded lines. They are not
        # statement opportunities. Reject other unsupported statement layouts.
        covered = executed - excluded
        require(not executed & missing and not missing & excluded,
                "contradictory line evidence")
        metrics = {"covered_lines": len(covered),
                   "num_statements": len(covered | missing),
                   "missing_lines": len(missing), "excluded_lines": len(excluded)}
        hit_arcs = set()
        miss_arcs = set()
        if branch:
            hit_arcs = identity_list(file.get("executed_branches"), True, "executed_branches")
            miss_arcs = identity_list(file.get("missing_branches"), True, "missing_branches")
            require(not hit_arcs & miss_arcs, "contradictory branch evidence")
            # Destinations may be negative exit markers, and no line-order
            # inference is used. Arc opportunities come from the report.
            require(all(a[0] in covered for a in hit_arcs),
                    "executed branch source was not covered")
            require(all(a[0] in covered | missing for a in miss_arcs),
                    "missing branch source is not a statement")
            metrics.update(num_branches=len(hit_arcs | miss_arcs),
                           covered_branches=len(hit_arcs), missing_branches=len(miss_arcs))
        else:
            require("executed_branches" not in file and "missing_branches" not in file,
                    "branch arrays in line-only report")
        validate_summary(summary, metrics, branch)
        for key, value in metrics.items():
            totals[key] += value
        budget += len(executed) + len(missing) + len(excluded) + len(hit_arcs) + len(miss_arcs)
        require(budget <= MAX_ITEMS, "identity budget exceeded")
        parsed[path] = (covered, covered | missing, excluded, hit_arcs, hit_arcs | miss_arcs)
    validate_summary(report.get("totals"), totals, branch)
    return (version, fmt, branch), parsed


def metric(before, after, total):
    diff = (after - before) * 100
    return {"opportunities": total, "baseline_covered": before,
            "candidate_covered": after,
            "baseline_percent": None if not total else str(Fraction(before * 100, total)),
            "candidate_percent": None if not total else str(Fraction(after * 100, total)),
            "delta_percentage_points": None if not total else str(Fraction(diff, total))}


def compare(base, cand, declared):
    bm, bf = base
    cm, cf = cand
    issues = []
    if not declared:
        issues.append({"reason": "alignment_not_declared"})
    if bm != cm:
        issues.append({"reason": "coverage_version_format_or_branch_mode_differs"})
    for path in sorted(bf.keys() - cf.keys()):
        issues.append({"file": path, "reason": "candidate_file_absent"})
    for path in sorted(cf.keys() - bf.keys()):
        issues.append({"file": path, "reason": "baseline_file_absent"})
    for path in sorted(bf.keys() & cf.keys()):
        b, c = bf[path], cf[path]
        for idx, reason in ((1, "statement_identities_differ"),
                            (2, "excluded_lines_differ"),
                            (4, "branch_arc_identities_differ")):
            if b[idx] != c[idx]:
                issues.append({"file": path, "reason": reason})
    if issues:
        return {"status": "not_comparable", "issues": issues,
                "totals": None, "files": []}, 3
    file_rows = []
    counts = [0] * 6
    lost_any = False
    for path in sorted(bf):
        b, c = bf[path], cf[path]
        lost, gained = b[0] - c[0], c[0] - b[0]
        la, ga = b[3] - c[3], c[3] - b[3]
        lost_any |= bool(lost or la)
        row = {"file": path, "line": metric(len(b[0]), len(c[0]), len(b[1])),
               "lost_lines": sorted(lost), "gained_lines": sorted(gained),
               "branch": metric(len(b[3]), len(c[3]), len(b[4])) if bm[2] else None,
               "lost_branches": sorted(la) if bm[2] else None,
               "gained_branches": sorted(ga) if bm[2] else None}
        file_rows.append(row)
        for i, val in enumerate((len(b[0]), len(c[0]), len(b[1]),
                                 len(b[3]), len(c[3]), len(b[4]))):
            counts[i] += val
    total = counts[2] + counts[5]
    status = "no_data" if not total else "regression" if lost_any else "no_observed_loss"
    return {"status": status, "issues": [],
            "alignment": "caller_declared_not_independently_verified",
            "branch_measured": bm[2],
            "totals": {"line": metric(*counts[:3]),
                       "branch": metric(*counts[3:]) if bm[2] else None},
            "files": file_rows}, 3 if not total else 1 if lost_any else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--aligned-source", action="store_true",
                        help="declare identical source identities and measurement scope/config")
    args = parser.parse_args()
    try:
        base = parse_report(load(args.baseline))
        cand = parse_report(load(args.candidate))
        report, rc = compare(base, cand, args.aligned_source)
        print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))
        return rc
    except (EvidenceError, OSError, ValueError, OverflowError, RecursionError) as exc:
        print("invalid evidence: " + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
