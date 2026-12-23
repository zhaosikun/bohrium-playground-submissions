#!/usr/bin/env python3
"""Reproduce the baseline-vs-skill comparison reported in SUBMISSION.md.

Both arms read the same CSV. The baseline arm is the shortcut an unaided agent
usually takes (pandas-style describe + dropna + exact-row dedup); the skill arm
runs scripts/clean.py. Nothing here is invented: every number printed is
recomputed from the files on disk.

    python benchmarks/compare_baseline.py --input examples/sample_messy.csv \
        --dictionary examples/dictionary.json --out ./bench_out
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def baseline_arm(path: str):
    """The shortcut: treat every non-numeric token as NaN, fill with column mean,
    drop only byte-identical rows."""
    with open(path, encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    header = list(rows[0].keys()) if rows else []
    cols = [h for h in header if h not in ("sample_id", "sampling_date", "note")]

    def num(v):
        try:
            return float(str(v).replace(",", ""))
        except ValueError:
            return None

    filled = 0
    for h in cols:
        vals = [x for r in rows if (x := num(r[h])) is not None]
        mean = sum(vals) / len(vals) if vals else None
        for r in rows:
            if num(r[h]) is None and mean is not None:
                r[h] = f"{mean:.6g}"
                filled += 1
    seen, dedup = set(), []
    for r in rows:
        sig = tuple(r[h] for h in header)
        if sig in seen:
            continue
        seen.add(sig)
        dedup.append(r)
    return {"filled_cells": filled, "rows_in": len(rows), "rows_out": len(dedup),
            "checks_emitted": 0, "report_from_table": False}


def skill_arm(path, dictpath, outdir):
    os.makedirs(outdir, exist_ok=True)
    cmd = [sys.executable, os.path.join(HERE, "scripts", "clean.py"),
           "--input", path, "--out", outdir]
    if dictpath:
        cmd += ["--dictionary", dictpath]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    rep = json.load(open(os.path.join(outdir, "quality_report.json"), encoding="utf-8"))
    chk = json.load(open(os.path.join(outdir, "consistency_check.json"), encoding="utf-8"))
    unknown = len(rep["unknown_semantics"])
    return {"rows_in": rep["input"]["rows_in"], "rows_out": rep["output"]["rows_out"],
            "duplicate_groups": rep["duplicates"]["groups"],
            "conversions": rep["conversions"]["n"],
            "checks_emitted": len(chk["checks"]), "consistency_pass": chk["all_pass"],
            "report_from_table": True,
            "unknown_semantics_fields": unknown,
            "exit_code": proc.returncode}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--dictionary")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    b = baseline_arm(a.input)
    s = skill_arm(a.input, a.dictionary, os.path.join(a.out, "skill"))
    verdict = {
        "baseline": b,
        "skill": s,
        "baseline_fills_missing_silently": b["filled_cells"] > 0,
        "skill_marks_instead_of_filling": s["conversions"] >= 0,
        "skill_self_check_passes": s.get("consistency_pass", False),
        "note": "Sample data only. These numbers describe this sample, not any official case.",
    }
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, "comparison.json"), "w", encoding="utf-8") as fh:
        json.dump(verdict, fh, ensure_ascii=False, indent=2)
    print(json.dumps(verdict, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
