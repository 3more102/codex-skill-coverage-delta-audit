import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / ".agents/skills/coverage-delta-audit/scripts/audit.py"

def report(hit=(1, 2), miss=(3, 4, 5), arcs=((2, 3),), missed=((2, -1),), branch=True, excluded=()):
    summary = {"covered_lines": len(set(hit)-set(excluded)),
               "num_statements": len(set(hit)-set(excluded))+len(miss),
               "missing_lines": len(miss), "excluded_lines": len(excluded)}
    item = {"executed_lines": list(hit), "missing_lines": list(miss),
            "excluded_lines": list(excluded), "summary": summary}
    if branch:
        summary.update(num_branches=len(arcs)+len(missed),
                       covered_branches=len(arcs), missing_branches=len(missed))
        item.update(executed_branches=list(arcs), missing_branches=list(missed))
    return {"meta":{"version":"7.10.0","format":3,"branch_coverage":branch},
            "files":{"example.py": item}, "totals":dict(summary)}

def no_branch(hit=(1,), miss=(2,), excluded=()):
    return report(hit, miss, branch=False, excluded=excluded)

class AuditTests(unittest.TestCase):
    def run_cli(self, a, b, aligned=True, raw_a=False, raw_b=False):
        with tempfile.TemporaryDirectory() as directory:
            p, q = (Path(directory) / v for v in ("a.json","b.json"))
            p.write_text(a if raw_a else json.dumps(a), encoding="utf-8")
            q.write_text(b if raw_b else json.dumps(b), encoding="utf-8")
            before = p.read_bytes(), q.read_bytes()
            run = subprocess.run([sys.executable,str(SCRIPT),str(p),str(q)] +
                (["--aligned-source"] if aligned else []), capture_output=True, text=True)
            self.assertEqual(before, (p.read_bytes(),q.read_bytes()))
            return run.returncode, json.loads(run.stdout) if run.stdout else None
    def test_example_regression_despite_gain(self):
        with (ROOT/"examples/baseline.json").open() as f: a=json.load(f)
        with (ROOT/"examples/candidate.json").open() as f: b=json.load(f)
        rc, out=self.run_cli(a,b)
        self.assertEqual(rc,1); self.assertEqual(out["status"],"regression")
        self.assertEqual(out["totals"]["line"]["delta_percentage_points"],"20")
        self.assertEqual(out["files"][0]["lost_lines"],[2])
        self.assertEqual(out["files"][0]["lost_branches"],[[1,3]])
    def test_no_loss(self):
        a=no_branch(); b=no_branch((1,2),())
        rc,out=self.run_cli(a,b)
        self.assertEqual(rc,0); self.assertEqual(out["files"][0]["gained_lines"],[2])
        self.assertIsNone(out["totals"]["branch"])
    def test_exact_fraction(self):
        a=no_branch((1,),(2,3)); b=no_branch((1,2),(3,))
        rc,out=self.run_cli(a,b)
        self.assertEqual(rc,0); self.assertEqual(out["totals"]["line"]["candidate_percent"],"200/3")
    def test_no_coverage_not_no_data(self):
        a=no_branch((),(1,2))
        rc,out=self.run_cli(a,a)
        self.assertEqual(rc,0);self.assertEqual(out["totals"]["line"]["candidate_percent"],"0")
    def test_no_data(self):
        a=no_branch((),())
        rc,out=self.run_cli(a,a)
        self.assertEqual(rc,3);self.assertEqual(out["status"],"no_data")
        self.assertIsNone(out["totals"]["line"]["candidate_percent"])
    def test_empty_report(self):
        a=no_branch((),());a["files"]={}
        self.assertEqual(self.run_cli(a,a)[0],3)
    def test_no_branch_opportunities(self):
        a=report((1,),(),(),())
        rc,out=self.run_cli(a,a);self.assertEqual(rc,0)
        self.assertEqual(out["totals"]["branch"]["opportunities"],0)
        self.assertIsNone(out["totals"]["branch"]["candidate_percent"])
    def test_alignment_required(self):
        a=report();self.assertEqual(self.run_cli(a,a,False)[0],3)
    def test_file_disappears(self):
        a=report();b=copy.deepcopy(a)
        b["files"]["other.py"]=b["files"].pop("example.py")
        rc,out=self.run_cli(a,b)
        self.assertEqual(rc,3);self.assertEqual(len(out["issues"]),2)
    def test_line_identity_change_same_count(self):
        self.assertEqual(self.run_cli(no_branch(),no_branch((1,),(3,)))[0],3)
    def test_exclusion_change(self):
        self.assertEqual(self.run_cli(no_branch(excluded=(9,)),no_branch(excluded=(10,)))[0],3)
    def test_branch_destination_change(self):
        self.assertEqual(self.run_cli(report(),report(missed=((2,-2),)))[0],3)
    def test_branch_mode_change(self):
        self.assertEqual(self.run_cli(report(),no_branch((1,2),(3,4,5)))[0],3)
    def test_version_change(self):
        a=report();b=copy.deepcopy(a);b["meta"]["version"]="7.10.1"
        self.assertEqual(self.run_cli(a,b)[0],3)
    def test_format_change(self):
        a=report();b=copy.deepcopy(a);b["meta"]["format"]=2
        self.assertEqual(self.run_cli(a,b)[0],3)
    def test_executed_excluded(self):
        a=no_branch((1,9),(2,),(9,));b=no_branch((1,),(2,),(9,))
        rc,out=self.run_cli(a,b);self.assertEqual(rc,0)
        self.assertEqual(out["totals"]["line"]["opportunities"],2)
    def test_duplicate_line(self):
        a=no_branch();a["files"]["example.py"]["executed_lines"]=[1,1]
        self.assertEqual(self.run_cli(a,a)[0],2)
    def test_duplicate_arc(self):
        a=report();a["files"]["example.py"]["executed_branches"]=[[1,3],[1,3]]
        self.assertEqual(self.run_cli(a,a)[0],2)
    def test_overlap(self):
        a=no_branch((1,),(1,));self.assertEqual(self.run_cli(a,a)[0],2)
    def test_bool_identity(self):
        a=no_branch((True,),(2,));self.assertEqual(self.run_cli(a,a)[0],2)
    def test_bad_count(self):
        a=report();a["files"]["example.py"]["summary"]["covered_lines"]=999
        self.assertEqual(self.run_cli(a,a)[0],2)
    def test_bad_total(self):
        a=report();a["totals"]["num_statements"]=99
        self.assertEqual(self.run_cli(a,a)[0],2)
    def test_missing_arcs(self):
        a=report();del a["files"]["example.py"]["executed_branches"]
        self.assertEqual(self.run_cli(a,a)[0],2)
    def test_line_only_with_branch_arrays(self):
        a=no_branch();a["files"]["example.py"]["executed_branches"]=[]
        self.assertEqual(self.run_cli(a,a)[0],2)
    def test_branch_overlap(self):
        a=report(missed=((2,3),));self.assertEqual(self.run_cli(a,a)[0],2)
    def test_duplicate_json_key(self):
        self.assertEqual(self.run_cli('{"meta":{},"meta":{}}',report(),raw_a=True)[0],2)
    def test_nonfinite_nan(self):
        self.assertEqual(self.run_cli('{"x":NaN}',report(),raw_a=True)[0],2)
    def test_nonfinite_overflow(self):
        self.assertEqual(self.run_cli('{"x":1e999}',report(),raw_a=True)[0],2)
    def test_invalid_branch_source(self):
        self.assertEqual(self.run_cli(report(arcs=((3,1),)),report())[0],2)
    def test_invalid_branch_zero(self):
        self.assertEqual(self.run_cli(report(arcs=((2,0),)),report())[0],2)
    def test_malformed(self):
        self.assertEqual(self.run_cli('{',report(),raw_a=True)[0],2)
    def test_oversize(self):
        self.assertEqual(self.run_cli(' '* (8*1024*1024+1),report(),raw_a=True)[0],2)
    def test_symlink(self):
        with tempfile.TemporaryDirectory() as directory:
            p=Path(directory)/"a.json";p.write_text(json.dumps(report()))
            q=Path(directory)/"b.json";q.symlink_to(p)
            rc=subprocess.run([sys.executable,str(SCRIPT),str(p),str(q),
                               "--aligned-source"],capture_output=True).returncode
            self.assertEqual(rc,2)
    def test_multi_file_weighted_total(self):
        a=no_branch((1,),(2,3)); b=no_branch((1,2),(3,))
        for r in (a,b):
            item=no_branch((1,),())["files"]["example.py"];r["files"]["second.py"]=item
            for k,v in item["summary"].items():r["totals"][k]+=v
        rc,out=self.run_cli(a,b);self.assertEqual(rc,0)
        self.assertEqual(out["totals"]["line"]["baseline_percent"],"50")
        self.assertEqual(out["totals"]["line"]["candidate_percent"],"75")

if __name__ == "__main__":
    unittest.main()
