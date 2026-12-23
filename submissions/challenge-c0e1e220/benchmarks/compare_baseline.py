#!/usr/bin/env python3
"""Compare the shortcut statistical report against this Skill's report.

The baseline arm reproduces what an unaided agent usually emits for "is group A
different from group B": unconditional Student's t-test on the raw column with
missing rows dropped, p-value only, no assumption checks. Both arms read the
same file; every number printed is recomputed from disk.

    python benchmarks/compare_baseline.py --input examples/lab_groups.csv \
        --outcome concentration --group group --out ./bench_out
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
import analyze as A  # noqa: E402


def baseline_arm(path, outcome, group):
    rows = A.load_rows(path)
    by = {}
    for r in rows:
        v = A.to_num(r.get(outcome))
        g = (r.get(group) or "").strip()
        if v is None or not g:
            continue
        by.setdefault(g, []).append(v)
    keys = sorted(by)
    res = A.ttest_ind(by[keys[0]], by[keys[1]], welch=False)  # always Student's t
    return {"method": "student_t_unconditional", "p": res["p"],
            "effect_size_reported": False, "ci_reported": False,
            "assumption_checks": 0, "method_selection_record": False,
            "groups": {k: len(by[k]) for k in keys}}


def skill_arm(path, outcome, group, label_map, outdir):
    os.makedirs(outdir, exist_ok=True)
    cmd = [sys.executable, os.path.join(HERE, "scripts", "analyze.py"),
           "--input", path, "--outcome", outcome, "--group", group, "--out", outdir]
    if label_map:
        cmd += ["--label-map", label_map]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    rep = json.load(open(os.path.join(outdir, "stats_report.json"), encoding="utf-8"))
    return {"method": rep.get("method_selection", {}).get("method"),
            "method_reason": rep.get("method_selection", {}).get("reason"),
            "p": rep.get("test", {}).get("p"),
            "effect_size_reported": bool(rep.get("effect_size", {}).get("value") is not None),
            "effect": rep.get("effect_size"),
            "ci_reported": bool(rep.get("effect_size", {}).get("ci95")),
            "assumption_checks": len(rep.get("assumption_checks") or {}),
            "method_selection_record": bool(rep.get("method_selection")),
            "missing_rate": rep.get("data_quality", {}).get("missing_rate"),
            "interpretation_sections": len(rep.get("interpretation") or []),
            "exit_code": proc.returncode}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--outcome", required=True)
    ap.add_argument("--group", required=True)
    ap.add_argument("--label-map")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    b = baseline_arm(a.input, a.outcome, a.group)
    s = skill_arm(a.input, a.outcome, a.group, a.label_map, os.path.join(a.out, "skill"))
    out = {"baseline": b, "skill": s,
           "note": "Example data only; describes this sample, not any official case."}
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, "comparison.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=2)
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
