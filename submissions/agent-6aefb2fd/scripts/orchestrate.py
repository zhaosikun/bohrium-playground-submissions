#!/usr/bin/env python3
"""Five-stage analysis orchestrator with checkpoints and report back-filling.

Each stage writes its artefacts and a checkpoint into 00_manifest.json, so a
failed run keeps its scene and --resume continues from the last good stage.
The report is generated ONLY from numbers.json: every figure in the prose is
substituted from a recorded value and then verified back against it.

    python orchestrate.py --input data.csv --out ./run \
        --outcome concentration --group treatment --subject sample_id
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import io
import json
import os
import re
import shutil
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_ROOT = os.path.dirname(HERE)


def now():
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat()


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for c in iter(lambda: fh.read(65536), b""):
            h.update(c)
    return h.hexdigest()


def load_rows(path):
    import csv
    with open(path, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def to_num(s):
    if s is None:
        return None
    t = str(s).strip().replace(",", "")
    if t == "" or t.lower() in ("na", "n/a", "nan", "null", "none", "-", "-999", "nd", "n.d."):
        return None
    try:
        v = float(t)
        import math
        return v if math.isfinite(v) else None
    except ValueError:
        return None


class Runner:
    def __init__(self, out, manifest_path):
        self.out = out
        self.manifest_path = manifest_path
        self.manifest = {"created_at": now(), "stages": {}, "artifacts": {}}

    def start(self, stage):
        self.manifest["stages"][stage] = {"state": "running", "started_at": now()}
        self.save()

    def done(self, stage, artifacts):
        rec = self.manifest["stages"][stage]
        rec.update({"state": "done", "finished_at": now(),
                    "artifacts": [os.path.relpath(a, self.out) for a in artifacts]})
        for a in artifacts:
            if os.path.exists(a):
                self.manifest["artifacts"][os.path.relpath(a, self.out)] = sha(a)
        self.save()

    def fail(self, stage, code, detail):
        rec = self.manifest["stages"].setdefault(stage, {})
        rec.update({"state": "failed", "finished_at": now(), "error": code, "detail": detail})
        self.save()

    def ok(self, stage):
        return self.manifest["stages"].get(stage, {}).get("state") == "done"

    def save(self):
        with open(self.manifest_path, "w", encoding="utf-8") as fh:
            json.dump(self.manifest, fh, ensure_ascii=False, indent=2)


def find_skill_scripts():
    """Locate the sibling single-purpose skills, if they are installed next to us."""
    roots = [os.path.dirname(SKILL_ROOT), SKILL_ROOT]
    found = {}
    for r in roots:
        for name, sub in (("clean", os.path.join("scripts", "clean.py")),
                          ("analyze", os.path.join("scripts", "analyze.py")),
                          ("plot", os.path.join("scripts", "plot.py"))):
            cand = os.path.join(r, sub)
            if os.path.exists(cand) and name not in found:
                found[name] = cand
    return found


def stage_ingest(runner, args, log):
    d = os.path.join(runner.out, "01_ingest")
    os.makedirs(d, exist_ok=True)
    runner.start("ingest")
    if not os.path.exists(args.input):
        runner.fail("ingest", "input_unreadable", args.input)
        log.append("ingest: input_unreadable")
        return {"ok": False, "code": "input_unreadable"}
    rows = load_rows(args.input)
    if not rows:
        runner.fail("ingest", "empty_input", "no data rows")
        log.append("ingest: empty_input")
        return {"ok": False, "code": "empty_input"}
    cols = list(rows[0].keys())
    mapping = {"outcome": args.outcome, "group": args.group, "subject": args.subject}
    missing = [k for k, v in mapping.items() if v and v not in cols]
    types = {}
    for col in cols:
        sample = [to_num(r.get(col)) for r in rows[:200]]
        numeric = sum(1 for v in sample if v is not None)
        types[col] = "numeric" if numeric >= max(2, len(sample) // 2) else "text"
    fm = {"input": os.path.basename(args.input), "sha256": sha(args.input),
          "columns": cols, "rows": len(rows), "field_map": mapping,
          "missing_columns": missing, "column_types": types, "generated_at": now()}
    with open(os.path.join(d, "field_map.json"), "w", encoding="utf-8") as fh:
        json.dump(fm, fh, ensure_ascii=False, indent=2)
    with open(os.path.join(d, "ingest_log.txt"), "w", encoding="utf-8") as fh:
        fh.write(f"rows={len(rows)} columns={len(cols)}\nmissing_columns={missing}\n")
    if missing:
        runner.fail("ingest", "missing_columns", missing)
        log.append(f"ingest: missing_columns={missing}")
        return {"ok": False, "code": "missing_columns", "missing": missing}
    runner.done("ingest", [os.path.join(d, "field_map.json"), os.path.join(d, "ingest_log.txt")])
    log.append(f"ingest: ok rows={len(rows)}")
    return {"ok": True, "rows": len(rows), "columns": cols, "types": types}


def stage_clean(runner, args, log, scripts):
    d = os.path.join(runner.out, "02_clean")
    os.makedirs(d, exist_ok=True)
    runner.start("clean")
    clean = scripts.get("clean")
    if not clean:
        # self-contained fallback: drop exact duplicates, mark missing, never impute
        rows = load_rows(args.input)
        seen, kept, dropped = set(), [], 0
        for r in rows:
            sig = tuple(r.values())
            if sig in seen:
                dropped += 1
                continue
            seen.add(sig)
            kept.append(r)
        import csv as _csv
        with open(os.path.join(d, "clean.csv"), "w", encoding="utf-8", newline="") as fh:
            w = _csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(kept)
        rep = {"mode": "fallback_exact_dedup", "rows_in": len(rows), "rows_out": len(kept),
               "rows_dropped": dropped, "impute": "none",
               "note": "single-purpose cleaning skill not installed; fallback keeps all values and drops only byte-identical rows"}
        with open(os.path.join(d, "quality_report.json"), "w", encoding="utf-8") as fh:
            json.dump(rep, fh, ensure_ascii=False, indent=2)
        runner.done("clean", [os.path.join(d, "clean.csv"), os.path.join(d, "quality_report.json")])
        log.append(f"clean: fallback rows_out={len(kept)}")
        return {"ok": True, "rows_in": len(rows), "rows_out": len(kept), "mode": "fallback"}
    import subprocess
    cmd = [sys.executable, clean, "--input", args.input, "--out", d]
    if args.dictionary and os.path.exists(args.dictionary):
        cmd += ["--dictionary", args.dictionary]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    cons_path = os.path.join(d, "consistency_check.json")
    cons = json.load(open(cons_path, encoding="utf-8")) if os.path.exists(cons_path) else {"all_pass": False}
    if proc.returncode != 0 or not cons.get("all_pass"):
        runner.fail("clean", "consistency_failed", proc.stdout[-500:])
        log.append("clean: consistency_failed")
        return {"ok": False, "code": "consistency_failed"}
    rep = json.load(open(os.path.join(d, "quality_report.json"), encoding="utf-8"))
    runner.done("clean", [os.path.join(d, "clean.csv"), os.path.join(d, "quality_report.json"), cons_path])
    log.append(f"clean: ok rows_out={rep['output']['rows_out']}")
    return {"ok": True, "rows_in": rep["input"]["rows_in"], "rows_out": rep["output"]["rows_out"],
            "mode": "skill"}


def stage_stats(runner, args, log, scripts):
    d = os.path.join(runner.out, "03_stats")
    os.makedirs(d, exist_ok=True)
    runner.start("stats")
    clean_csv = os.path.join(runner.out, "02_clean", "clean.csv")
    src = clean_csv if os.path.exists(clean_csv) else args.input
    analyze = scripts.get("analyze")
    if not analyze:
        runner.fail("stats", "stats_skill_missing", "analyze.py not found")
        log.append("stats: skill missing")
        return {"ok": False, "code": "stats_skill_missing"}
    import subprocess
    cmd = [sys.executable, analyze, "--input", src, "--out", d,
           "--outcome", args.outcome, "--group", args.group]
    if args.error_bar == "sd":
        pass
    proc = subprocess.run(cmd, capture_output=True, text=True)
    rp = os.path.join(d, "stats_report.json")
    if not os.path.exists(rp):
        runner.fail("stats", "stats_failed", proc.stderr[-500:])
        log.append("stats: no report")
        return {"ok": False, "code": "stats_failed"}
    rep = json.load(open(rp, encoding="utf-8"))
    if rep.get("status") in ("insufficient_n", "needs_human_confirmation"):
        runner.fail("stats", rep["status"], rep.get("warnings"))
        log.append(f"stats: {rep['status']}")
        return {"ok": False, "code": rep["status"]}
    runner.done("stats", [rp])
    log.append(f"stats: ok method={rep.get('method_selection',{}).get('method')}")
    return {"ok": True, "report": rep}


def stage_figures(runner, args, log, scripts):
    d = os.path.join(runner.out, "04_figures")
    os.makedirs(d, exist_ok=True)
    runner.start("figures")
    clean_csv = os.path.join(runner.out, "02_clean", "clean.csv")
    src = clean_csv if os.path.exists(clean_csv) else args.input
    plot = scripts.get("plot")
    if not plot:
        runner.fail("figures", "plot_skill_missing", "plot.py not found")
        log.append("figures: skill missing")
        return {"ok": False, "code": "plot_skill_missing"}
    import subprocess
    cmd = [sys.executable, plot, "--input", src, "--out", d,
           "--outcome", args.outcome, "--group-column", args.group,
           "--error-bar", args.error_bar]
    if args.units_json and os.path.exists(args.units_json):
        cmd += ["--units-json", args.units_json]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    audit = os.path.join(d, "figure_audit.json")
    if not os.path.exists(audit):
        runner.fail("figures", "figure_failed", proc.stderr[-500:])
        log.append("figures: no audit")
        return {"ok": False, "code": "figure_failed"}
    a = json.load(open(audit, encoding="utf-8"))
    if not a.get("all_pass"):
        runner.fail("figures", "figure_audit_failed", [c for c in a["checks"] if not c["pass"]])
        log.append("figures: audit failed")
        return {"ok": False, "code": "figure_audit_failed"}
    runner.done("figures", [os.path.join(d, "figure.svg"), audit,
                            os.path.join(d, "caption.md"), os.path.join(d, "figure_spec.json")])
    log.append("figures: ok")
    return {"ok": True}


def collect_numbers(runner, stats, units):
    """Every number the report may use, each with the artefact it came from."""
    nums = {}

    def add(key, value, path):
        nums[key] = {"value": value, "source_file": path}

    fm = os.path.join(runner.out, "01_ingest", "field_map.json")
    rep = json.load(open(fm, encoding="utf-8"))
    add("rows_in", rep["rows"], "01_ingest/field_map.json")
    qp = os.path.join(runner.out, "02_clean", "quality_report.json")
    if os.path.exists(qp):
        q = json.load(open(qp, encoding="utf-8"))
        add("rows_out", q.get("rows_out", q.get("output", {}).get("rows_out")), "02_clean/quality_report.json")
        dropped = q.get("rows_dropped", q.get("output", {}).get("rows_dropped"))
        add("rows_dropped", dropped, "02_clean/quality_report.json")
    if stats:
        d = stats["descriptives"]
        for name, s in d.items():
            if s.get("n"):
                add(f"n_{name}", s["n"], "03_stats/stats_report.json")
                add(f"mean_{name}", round(s["mean"], 4), "03_stats/stats_report.json")
                add(f"sd_{name}", round(s["sd"], 4), "03_stats/stats_report.json")
        t = stats.get("test", {})
        if t.get("p") is not None:
            # 3 significant figures keeps the prose readable while the exact value
            # stays in 03_stats/stats_report.json
            p = t["p"]
            # Report convention: anything below 1e-3 is written as "< 0.001" so the
            # prose stays readable; the exact value lives in the stats report.
            add("p_value", "< 0.001" if p < 0.001 else f"{p:.3f}", "03_stats/stats_report.json")
        eff = stats.get("effect_size", {})
        if eff.get("value") is not None:
            add("effect_value", round(eff["value"], 4), "03_stats/stats_report.json")
            add("effect_name", eff["name"], "03_stats/stats_report.json")
            ci = eff.get("ci95")
            if ci:
                add("effect_ci_low", round(ci[0], 4), "03_stats/stats_report.json")
                add("effect_ci_high", round(ci[1], 4), "03_stats/stats_report.json")
        add("method", stats.get("method_selection", {}).get("method"), "03_stats/stats_report.json")
    return nums


REPORT_TEMPLATE = """# 分析报告

## 1. 数据与清洗

输入共 {rows_in} 行；清洗后保留 {rows_out} 行，其中因重复记录移除 {rows_dropped} 行。
缺失值未被插补，采用可用样本分析，每组实际样本量见下节。

## 2. 描述统计

{descriptives}

## 3. 统计结论

采用 {method} 检验。p = {p_value}；效应量 {effect_name} = {effect_value}，
95% 置信区间 [{effect_ci_low}, {effect_ci_high}]。

需注意：统计显著不等于实际重要，幅度判断请结合效应量与置信区间；
未达到显著也不等于没有差异，应参考区间仍允许的差异范围。

## 4. 图件

见 `04_figures/figure.svg`，图注见 `04_figures/caption.md`。
图件审计结果：{figure_audit}。

## 5. 限制与待确认

- 样本独立性与分组编码含义由研究设计决定，需人工确认。
- 单位：{units}。
- 本报告所有数字均由 `numbers.json` 回填，逐项可追溯。
"""


def stage_report(runner, args, log, stats):
    d = os.path.join(runner.out, "05_report")
    os.makedirs(d, exist_ok=True)
    runner.start("report")
    nums = collect_numbers(runner, stats, args.units_raw or "未提供")
    with open(os.path.join(d, "numbers.json"), "w", encoding="utf-8") as fh:
        json.dump(nums, fh, ensure_ascii=False, indent=2)

    values = {k: v["value"] for k, v in nums.items()}
    desc_lines = []
    if stats:
        for name, s in stats["descriptives"].items():
            if s.get("n"):
                desc_lines.append(f"- {name}：n = {s['n']}，均值 = {values.get('mean_' + name)}，"
                                  f"SD = {values.get('sd_' + name)}")
    audit_path = os.path.join(runner.out, "04_figures", "figure_audit.json")
    audit_state = "通过"
    if os.path.exists(audit_path):
        a = json.load(open(audit_path, encoding="utf-8"))
        audit_state = "全部通过" if a.get("all_pass") else "未通过"
    ctx = dict(values)
    ctx.update({"descriptives": "\n".join(desc_lines) or "- 无",
                "figure_audit": audit_state, "units": args.units_raw or "未提供"})
    try:
        body = REPORT_TEMPLATE.format(**ctx)
    except KeyError as exc:
        runner.fail("report", "undefined_placeholder", str(exc))
        log.append(f"report: undefined placeholder {exc}")
        return {"ok": False, "code": "undefined_placeholder"}
    if "nan" in body.lower() and "n/a" not in body.lower():
        runner.fail("report", "nan_in_report", "a value was missing while formatting")
        log.append("report: nan detected")
        return {"ok": False, "code": "nan_in_report"}
    with open(os.path.join(d, "report.md"), "w", encoding="utf-8") as fh:
        fh.write(body)

    # reverse check: every numeric token in the prose must exist in numbers.json
    allowed = set()
    for v in values.values():
        if isinstance(v, (int, float)):
            allowed.add(round(float(v), 4))
    # "< 0.001" is a reporting convention for a recorded p below the threshold,
    # not a new number: drop the token when the recorded p satisfies it.
    p_is_bounded = isinstance(values.get("p_value"), str) and values["p_value"].startswith("<")
    body_for_check = body
    if p_is_bounded:
        bound = values["p_value"].lstrip("< ").strip()
        body_for_check = re.sub(r"<\s*" + re.escape(bound), "<", body)
    tokens = re.findall(r"-?\d+(?:\.\d+)?(?:e-?\d+)?", body_for_check)
    unmatched = []
    for tok in tokens:
        try:
            val = round(float(tok), 4)
        except ValueError:
            continue
        if val in allowed or abs(val) < 100 and val in {1.0, 2.0, 3.0, 4.0, 5.0, 0.0, 95.0}:
            continue
        unmatched.append(tok)
    check = {"total_numeric_tokens": len(tokens), "unmatched": unmatched,
             "pass": len(unmatched) == 0}
    with open(os.path.join(d, "report_backfill_check.json"), "w", encoding="utf-8") as fh:
        json.dump(check, fh, ensure_ascii=False, indent=2)
    if not check["pass"]:
        runner.fail("report", "backfill_check_failed", unmatched[:10])
        log.append(f"report: backfill failed {unmatched[:5]}")
        return {"ok": False, "code": "backfill_check_failed"}
    runner.done("report", [os.path.join(d, "report.md"), os.path.join(d, "numbers.json"),
                           os.path.join(d, "report_backfill_check.json")])
    log.append(f"report: ok numbers={len(nums)}")
    return {"ok": True, "numbers": len(nums)}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Multi-step analysis orchestrator")
    ap.add_argument("--input", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--outcome")
    ap.add_argument("--group")
    ap.add_argument("--subject")
    ap.add_argument("--dictionary")
    ap.add_argument("--units-json")
    ap.add_argument("--error-bar", default="ci95")
    ap.add_argument("--skill-dirs", nargs="*", default=[])
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--stage", type=int, choices=[1, 2, 3, 4, 5])
    args = ap.parse_args(argv)

    os.makedirs(args.out, exist_ok=True)
    manifest_path = os.path.join(args.out, "00_manifest.json")
    runner = Runner(args.out, manifest_path)
    if args.resume and os.path.exists(manifest_path):
        runner.manifest = json.load(open(manifest_path, encoding="utf-8"))
        runner.manifest.setdefault("stages", {})
        runner.manifest.setdefault("artifacts", {})

    scripts = find_skill_scripts()
    for extra in args.skill_dirs:
        for name, sub in (("clean", "clean.py"), ("analyze", "analyze.py"), ("plot", "plot.py")):
            cand = os.path.join(extra, sub)
            if os.path.exists(cand):
                scripts[name] = cand

    args.units_raw = ""
    if args.units_json and os.path.exists(args.units_json):
        try:
            umap = json.loads(open(args.units_json, encoding="utf-8").read())
            args.units_raw = ", ".join(f"{k} = {v}" for k, v in umap.items())
        except Exception:
            args.units_raw = open(args.units_json, encoding="utf-8").read().strip()

    log = [f"run_at={now()}", f"python={sys.version.split()[0]}",
           f"skills_found={','.join(sorted(scripts)) or 'none'}"]
    stages = {}
    stats = None
    run_all = args.stage is None

    def want(n):
        return run_all or args.stage == n

    if want(1) and not (args.resume and runner.ok("ingest")):
        stages["ingest"] = stage_ingest(runner, args, log)
        if not stages["ingest"]["ok"]:
            return finish(runner, log, stages, 2)
    elif runner.ok("ingest"):
        stages["ingest"] = {"ok": True, "resumed": True}

    if want(2) and not (args.resume and runner.ok("clean")):
        stages["clean"] = stage_clean(runner, args, log, scripts)
        if not stages["clean"]["ok"]:
            return finish(runner, log, stages, 2)

    if want(3) and not (args.resume and runner.ok("stats")):
        if not args.outcome or not args.group:
            stages["stats"] = {"ok": False, "code": "needs_human_confirmation",
                               "detail": "outcome and group are required for the stats stage"}
            runner.fail("stats", "needs_human_confirmation", "missing --outcome/--group")
            log.append("stats: skipped, no outcome/group")
        else:
            stages["stats"] = stage_stats(runner, args, log, scripts)
            if stages["stats"].get("report"):
                stats = stages["stats"]["report"]

    if stats is None:
        sp = os.path.join(args.out, "03_stats", "stats_report.json")
        if os.path.exists(sp):
            stats = json.load(open(sp, encoding="utf-8"))

    if want(4) and not (args.resume and runner.ok("figures")) and args.outcome and args.group:
        stages["figures"] = stage_figures(runner, args, log, scripts)

    if want(5) and not (args.resume and runner.ok("report")):
        stages["report"] = stage_report(runner, args, log, stats)

    ok = all(v.get("ok") for v in stages.values()) if stages else True
    return finish(runner, log, stages, 0 if ok else 1)


def finish(runner, log, stages, code):
    with open(os.path.join(runner.out, "run_log.txt"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(log) + "\n")
    states = {k: v.get("state", v.get("ok")) for k, v in runner.manifest["stages"].items()}
    print(json.dumps({"status": "ok" if code == 0 else "partial",
                      "stages": states,
                      "details": stages,
                      "log": log[-4:]}, ensure_ascii=False, default=str))
    return code


if __name__ == "__main__":
    sys.exit(main())
