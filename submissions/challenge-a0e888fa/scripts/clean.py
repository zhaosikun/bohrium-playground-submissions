#!/usr/bin/env python3
"""Research data cleaning + quality audit pipeline (stdlib only).

Usage:
    python clean.py --input data.csv --out ./out
    python clean.py --input data.csv --dictionary dictionary.json --out ./out
    python clean.py --input data.csv --workorder workorder.json --out ./out --primary-key sample_id

Outputs (in --out): clean.csv, dropped_rows.csv, quality_report.json,
quality_report.md, consistency_check.json, rules_applied.json, run_log.txt
"""
from __future__ import annotations

import argparse
import csv
import datetime as _dt
import hashlib
import json
import math
import os
import re
import statistics
import sys

MISSING_UNRECORDED = {"", "na", "n/a", "nan", "null", "none", "-", "--", "?", "空缺", "缺失"}
MISSING_BELOW_DETECTION = {"-999", "-9999", "-999.0", "-9999.0", "nd", "n.d.", "未检出",
                           "未测", "未检测", "低于检出限", "bdl", "<lod", "—"}
TRUE_ZERO_TOKENS = {"0", "0.0", "0.00", "0e0"}

NUM_LIKE = re.compile(r"^[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?$")
NUM_PREFIX = re.compile(r"^([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)(.*)$")
TRAILING_UNIT = re.compile(r"^(\s*(?:μg|µg|ug|mg|g)\s*/\s*(?:ml|l|kg|g)|\s*(?:ppm|ppb|nm|mm|cm|°C|°F|%|K))$",
                           re.IGNORECASE | re.UNICODE)

UNIT_FACTORS = {  # to a canonical base per dimension; only reversible, exact-factor conversions
    "concentration_mg_l": {"mg/l": 1.0, "μg/ml": 1.0, "ug/ml": 1.0, "mg l-1": 1.0},
}


def canonical_unit(u: str) -> str:
    """Fold the many spellings of one unit onto a single key (μ/u/µ, spaces)."""
    s = (u or "").strip().lower().replace("\u03bc", "μ").replace("\u00b5", "μ")
    s = re.sub(r"\s*/\s*", "/", s).replace(" ", "")
    if s in ("ug/ml", "μ/ml", "μ g/ml"):
        s = "μg/ml"
    if s in ("mgl-1", "mg·l-1"):
        s = "mg/l"
    return s


def now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat()


def sha256_of(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def read_text_any(path: str):
    """Decode trying common encodings; never silently substitute characters."""
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return raw.decode(enc), enc, []
        except UnicodeDecodeError:
            continue
    text = raw.decode("utf-8", errors="replace")
    bad = text.count("\ufffd")
    return text, "utf-8/replace", [f"undecodable_bytes:{bad}"]


def sniff_delimiter(text: str) -> str:
    lines = [ln for ln in text.splitlines() if ln.strip()][:20]
    if not lines:
        return ","
    best, best_score = ",", -1
    for cand in (",", ";", "\t", "|"):
        counts = [ln.count(cand) for ln in lines]
        if not counts or counts[0] == 0:
            continue
        stable = sum(1 for c in counts if c == counts[0]) / len(counts)
        score = stable * 10 + counts[0]
        if score > best_score:
            best, best_score = cand, score
    return best


def load_table(path: str):
    text, enc, issues = read_text_any(path)
    delim = sniff_delimiter(text)
    rows = list(csv.reader(text.splitlines(), delimiter=delim))
    if not rows:
        return [], [], enc, issues, delim
    header = [h.strip().lstrip("\ufeff") for h in rows[0]]
    body = [r for r in rows[1:] if any(c.strip() for c in r)]
    widths = {len(r) for r in body}
    if len(widths) > 1:
        issues.append(f"ragged_rows:{sorted(widths)}")
    norm = []
    for r in body:
        r = list(r[:len(header)]) + [""] * max(0, len(header) - len(r))
        norm.append(r)
    return header, norm, enc, issues, delim


def parse_number(tok: str):
    """Return (float|None, note). Handles thousands separators and sci notation."""
    s = tok.strip().replace("\u00a0", " ")
    if s == "":
        return None, None
    s2 = s.replace(" ", "")
    note = None
    if re.match(r"^[+-]?\d{1,3}(,\d{3})+(\.\d+)?$", s2):
        s2 = s2.replace(",", "")
        note = "thousands_separator"
    if NUM_LIKE.match(s2):
        val = float(s2)
        if not math.isfinite(val):
            return None, "non_finite"
        return val, note
    # A value with a unit glued on ("0.22 ug/mL"): peel the number prefix, then
    # accept only a recognised trailing unit -- anything else stays unparsed
    # rather than being silently coerced.
    m = NUM_PREFIX.match(s)
    if m:
        core, rest = m.group(1), m.group(2)
        rest_clean = rest.replace("\u00a0", " ").replace("μ", "µ")
        unit_clean = re.sub(r"\s+", "", rest_clean)
        if rest and re.fullmatch(r"(µg|ug)/(ml|g)|mg/(l|kg)|g/l|ppm|ppb", unit_clean, re.IGNORECASE):
            return float(core), f"unit_suffix:{unit_clean}"
    return None, "unparsed"


def is_date_like(s: str) -> bool:
    if not s:
        return False
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%m/%d/%Y", "%Y.%m.%d",
                "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            _dt.datetime.strptime(s.strip()[:19], fmt)
            return True
        except ValueError:
            continue
    return False


def normalize_date(s: str):
    s = s.strip()
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%Y/%m/%d",
                "%d/%m/%Y", "%m/%d/%Y", "%Y.%m.%d"):
        try:
            d = _dt.datetime.strptime(s[:19], fmt)
            return d.strftime("%Y-%m-%d") + ("T" + d.strftime("%H:%M:%S") if " " in fmt or "T" in fmt else ""), fmt
        except ValueError:
            continue
    return None, None


def norm_key(s: str) -> str:
    s = s.strip().lower().replace("\u200b", "").replace("\u00a0", " ")
    s = re.sub(r"\s+", "", s)
    s = re.sub(r"^0+(?=\d)", "", s)
    return s


def tukey_bounds(vals):
    if len(vals) < 4:
        return None
    q = statistics.quantiles(vals, n=4, method="inclusive")
    q1, q3 = q[0], q[2]
    iqr = q3 - q1
    return q1 - 1.5 * iqr, q3 + 1.5 * iqr


def robust_z(x, vals):
    if len(vals) < 4:
        return 0.0
    med = statistics.median(vals)
    devs = [abs(v - med) for v in vals]
    mad = statistics.median(devs)
    if mad == 0:
        return 0.0
    return abs(x - med) / (1.4826 * mad)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Research data cleaning + quality audit")
    ap.add_argument("--input", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--dictionary")
    ap.add_argument("--workorder")
    ap.add_argument("--primary-key")
    ap.add_argument("--keep", choices=["first", "last", "most_complete"], default="most_complete")
    ap.add_argument("--impute", choices=["none", "mean", "median"], default="none")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    os.makedirs(args.out, exist_ok=True)
    log = [f"run_at={now_iso()}", f"input={args.input}"]
    status = "ok"
    issues: list[str] = []

    if not os.path.exists(args.input):
        with open(os.path.join(args.out, "run_log.txt"), "w", encoding="utf-8") as fh:
            fh.write("\n".join(log + [f"status=input_unreadable"]))
        print(json.dumps({"status": "input_unreadable", "input": args.input}))
        return 2

    digest = sha256_of(args.input)
    log.append(f"input_sha256={digest}")

    dictionary = {}
    if args.dictionary and os.path.exists(args.dictionary):
        txt, _, _ = read_text_any(args.dictionary)
        dictionary = json.loads(txt)
        if isinstance(dictionary, list):
            dictionary = {d.get("name") or d.get("field"): d for d in dictionary}
        if isinstance(dictionary.get("fields"), dict):
            dictionary = dictionary["fields"]
    workorder = {}
    if args.workorder and os.path.exists(args.workorder):
        txt, _, _ = read_text_any(args.workorder)
        workorder = json.loads(txt)

    header, body, enc, enc_issues, delim = load_table(args.input)
    issues.extend(enc_issues)
    log.append(f"encoding={enc} delimiter={delim!r} rows={len(body)} cols={len(header)}")
    if not header:
        status = "empty_input"

    rows = []
    for idx, r in enumerate(body):
        row = {"_row_id": idx + 1}
        for h, v in zip(header, r):
            row[h] = v
            row[h + "__raw"] = v
        rows.append(row)

    field_report = {}
    conversions = []
    qc_flags_by_row = {r["_row_id"]: [] for r in rows}

    # ---- classify cells -------------------------------------------------
    for h in header:
        spec = dictionary.get(h, {}) or {}
        sem = (spec.get("semantic") or "").lower()
        rng = spec.get("range") or spec.get("valid_range")
        unit = spec.get("unit")
        miss_codes = {str(c).strip().lower() for c in (spec.get("missing_codes") or [])}
        kinds = {"missing_unrecorded": 0, "missing_below_detection": 0, "true_zero": 0,
                 "out_of_range": 0, "non_numeric": 0}
        numeric_vals = []
        date_hits = 0
        is_numeric_col = False

        for r in rows:
            raw = r[h]
            stripped = row_raw = raw.strip()
            low = stripped.lower()
            if low in miss_codes:
                r[h] = ""
                kinds["missing_below_detection"] += 1
                qc_flags_by_row[r["_row_id"]].append(f"{h}:missing_below_detection")
                continue
            if low in MISSING_BELOW_DETECTION:
                r[h] = ""
                kinds["missing_below_detection"] += 1
                qc_flags_by_row[r["_row_id"]].append(f"{h}:missing_below_detection")
                continue
            if low in MISSING_UNRECORDED:
                r[h] = ""
                kinds["missing_unrecorded"] += 1
                qc_flags_by_row[r["_row_id"]].append(f"{h}:missing_unrecorded")
                continue
            val, note = parse_number(stripped)
            if val is not None:
                is_numeric_col = True
                if low in TRUE_ZERO_TOKENS and ("concentration" in sem or "content" in sem):
                    kinds["true_zero"] += 1
                if note and note.startswith("unit_suffix"):
                    src_unit = canonical_unit(note.split(":", 1)[1])
                    conv = UNIT_FACTORS.get("concentration_mg_l", {})
                    if src_unit in conv:
                        new_val = val * conv[src_unit]
                        r[h] = f"{new_val:.12g}"
                        conversions.append({"row_id": r["_row_id"], "field": h, "from": row_raw,
                                            "to": r[h], "factor": conv[src_unit], "unit": "mg/L"})
                        val = new_val
                    else:
                        # No declared conversion for this dimension: keep the digits,
                        # drop the unit text, and say so instead of implying a conversion.
                        r[h] = f"{val:.12g}"
                        qc_flags_by_row[r["_row_id"]].append(f"{h}:unit_suffix_stripped")
                elif note == "thousands_separator":
                    conversions.append({"row_id": r["_row_id"], "field": h, "from": row_raw,
                                        "to": f"{val:.12g}", "note": "thousands_separator"})
                    r[h] = f"{val:.12g}"
                if rng and (val < rng[0] or val > rng[1]):
                    kinds["out_of_range"] += 1
                    qc_flags_by_row[r["_row_id"]].append(f"{h}:physical_violation")
                numeric_vals.append(val)
            else:
                if is_date_like(stripped):
                    date_hits += 1
                    iso, fmt = normalize_date(stripped)
                    if iso and iso != stripped:
                        conversions.append({"row_id": r["_row_id"], "field": h, "from": row_raw,
                                            "to": iso, "note": f"date:{fmt}"})
                        r[h] = iso
                elif stripped:
                    kinds["non_numeric"] += 1

        n = len(rows) or 1
        missing_total = kinds["missing_unrecorded"] + kinds["missing_below_detection"]
        bounds = tukey_bounds(numeric_vals)
        outliers = []
        if bounds and is_numeric_col:
            lo, hi = bounds
            for r in rows:
                v, _ = parse_number(r[h])
                if v is None:
                    continue
                if v < lo or v > hi:
                    outliers.append({"row_id": r["_row_id"], "value": v})
                    qc_flags_by_row[r["_row_id"]].append(f"{h}:statistical_outlier")
                elif robust_z(v, numeric_vals) > 3.5:
                    outliers.append({"row_id": r["_row_id"], "value": v, "by": "robust_z"})
                    qc_flags_by_row[r["_row_id"]].append(f"{h}:statistical_outlier")

        field_report[h] = {
            "semantic": spec.get("semantic", "unknown"),
            "unit": unit if unit else ("unknown" if unit is None else unit),
            "unit_known": bool(unit),
            "n": len(rows),
            # missing_* count the delivered table (post de-duplication); the
            # *_input_* pair keeps the raw input figure for auditability.
            "missing_n": missing_total,
            "missing_rate": round(missing_total / n, 6),
            "missing_n_input": missing_total,
            "missing_rate_input": round(missing_total / n, 6),
            "missing_kind": {k: v for k, v in kinds.items() if v},
            "outlier_n": len(outliers),
            "outliers": outliers[:50],
            "tukey_bounds": [round(bounds[0], 12), round(bounds[1], 12)] if bounds else None,
            "dtype": "numeric" if (is_numeric_col and len(numeric_vals) >= max(2, len(rows) // 2))
                     else ("date" if date_hits else "text"),
            "all_missing": missing_total == len(rows) and len(rows) > 0,
            "imputed": 0,
        }

    # ---- duplicates -----------------------------------------------------
    pk = args.primary_key or next((f for f, s in dictionary.items() if isinstance(s, dict) and s.get("key")), None)
    key_inferred = False
    if not pk:
        pk = header[0] if header else None
        key_inferred = True

    seen = {}
    dup_groups = []
    for r in rows:
        k = norm_key(str(r.get(pk, "")))
        if k == "":
            continue
        seen.setdefault(k, []).append(r)

    for k, group in seen.items():
        if len(group) < 2:
            continue
        exact = all(len({str(g[h]) for g in group}) == 1 for h in header)
        keep = group[0]
        if args.keep == "last":
            keep = group[-1]
        elif args.keep == "most_complete":
            keep = sorted(group, key=lambda g: (-sum(1 for h in header if str(g[h]).strip()),
                                                g["_row_id"]))[0]
        gid = f"dup-{len(dup_groups) + 1}"
        for g in group:
            g["_dup_group"] = gid if g is not keep else ""
            g["_dup_keep"] = "1" if g is keep else "0"
        dup_groups.append({"group_id": gid, "key_field": pk, "key": k,
                           "kind": "duplicate_exact" if exact else "duplicate_approx",
                           "rows": [g["_row_id"] for g in group],
                           "kept": keep["_row_id"], "keep_basis": args.keep})

    # exact duplicates without a usable key
    sig = {}
    for r in rows:
        s = "|".join(str(r[h]) for h in header)
        sig.setdefault(s, []).append(r)
    for s, group in sig.items():
        if len(group) > 1 and not any(g.get("_dup_group") for g in group):
            gid = f"dup-{len(dup_groups) + 1}"
            for g in group:
                g["_dup_group"] = gid
                g["_dup_keep"] = "1" if g is group[0] else "0"
            dup_groups.append({"group_id": gid, "key_field": "(full_row)", "key": "|".join(str(group[0][h]) for h in header),
                               "kind": "duplicate_exact", "rows": [g["_row_id"] for g in group],
                               "kept": group[0]["_row_id"], "keep_basis": "first"})

    kept_rows = []
    dropped_rows = []
    for r in rows:
        if r.get("_dup_group") and r.get("_dup_keep") == "0":
            dropped_rows.append(r)
        else:
            kept_rows.append(r)

    # ---- optional imputation (explicit only) ---------------------------
    imputations = []
    if args.impute != "none":
        for h, rep in field_report.items():
            if rep["dtype"] != "numeric" or rep["missing_n"] == 0:
                continue
            vals = [v for r in kept_rows for v in [parse_number(r[h])[0]] if v is not None]
            if not vals:
                continue
            fill = statistics.fmean(vals) if args.impute == "mean" else statistics.median(vals)
            for r in kept_rows:
                if str(r[h]).strip() == "":
                    r[h] = f"{fill:.12g}"
                    rep["imputed"] += 1
                    imputations.append({"row_id": r["_row_id"], "field": h, "value": r[h],
                                        "basis": f"{args.impute}(n={len(vals)})"})

    # ---- write outputs --------------------------------------------------
    def write_csv(path, rs):
        out_header = ["_row_id"] + [c for c in header for _ in (0,)] + \
                     [h + "__raw" for h in header] + ["_dup_group", "_qc_flags"]
        seen_h = []
        for h in out_header:
            if h not in seen_h:
                seen_h.append(h)
        with open(path, "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=seen_h, extrasaction="ignore")
            w.writeheader()
            for r in rs:
                r2 = dict(r)
                r2["_qc_flags"] = ";".join(sorted(set(qc_flags_by_row.get(r["_row_id"], []))))
                w.writerow(r2)

    if not args.dry_run:
        write_csv(os.path.join(args.out, "clean.csv"), kept_rows)
        write_csv(os.path.join(args.out, "dropped_rows.csv"), dropped_rows)

    # ---- recompute report from the written table (no hand-written numbers)
    report = {
        "input": {"path": os.path.basename(args.input), "sha256": digest, "encoding": enc,
                  "delimiter": delim, "columns": header, "rows_in": len(rows)},
        "output": {"rows_out": len(kept_rows), "rows_dropped": len(dropped_rows)},
        "primary_key": {"field": pk, "inferred": key_inferred},
        "fields": field_report,
        "duplicates": {"groups": len(dup_groups), "rows_affected": sum(len(g["rows"]) - 1 for g in dup_groups),
                       "details": dup_groups},
        "conversions": {"n": len(conversions), "details": conversions[:200]},
        "imputation_basis": imputations[:200] if imputations else "none (default: mark, do not fill)",
        "unknown_semantics": [h for h in header if h not in dictionary],
        "issues": issues,
        "status": status,
        "generated_at": now_iso(),
    }

    checks = []
    checks.append(_check("rows_out_equals_written", len(kept_rows), report["output"]["rows_out"]))
    checks.append(_check("rows_in_minus_dropped", len(rows) - len(dropped_rows), len(kept_rows)))
    if not args.dry_run:
        with open(os.path.join(args.out, "clean.csv"), encoding="utf-8") as fh:
            n_written = sum(1 for _ in fh) - 1
        checks.append(_check("clean_csv_row_count", n_written, len(kept_rows)))
        # re-read and verify missing counts per field match the report
        with open(os.path.join(args.out, "clean.csv"), encoding="utf-8") as fh:
            rd = list(csv.DictReader(fh))
        # The report describes the delivered table: recount on kept rows only, so a
        # duplicate that was dropped cannot inflate a missing count.
        for h, rep in field_report.items():
            actual_missing = sum(1 for r in rd if str(r.get(h, "")).strip() == "")
            expected_missing = sum(1 for r in kept_rows if str(r.get(h, "")).strip() == "")
            rep["missing_n"] = expected_missing
            rep["missing_rate"] = round(expected_missing / (len(rd) or 1), 6)
            rep["n"] = len(rd)
            checks.append(_check(f"missing_n[{h}]", actual_missing, expected_missing))
    all_pass = all(c["pass"] for c in checks)

    consistency = {"all_pass": all_pass, "checks": checks, "generated_at": now_iso()}

    if not args.dry_run:
        with open(os.path.join(args.out, "quality_report.json"), "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)
        with open(os.path.join(args.out, "consistency_check.json"), "w", encoding="utf-8") as fh:
            json.dump(consistency, fh, ensure_ascii=False, indent=2)
        with open(os.path.join(args.out, "rules_applied.json"), "w", encoding="utf-8") as fh:
            json.dump({"dictionary_fields": list(dictionary),
                       "missing_codes_default": sorted(MISSING_BELOW_DETECTION),
                       "missing_tokens_default": sorted(x for x in MISSING_UNRECORDED if x),
                       "tukey_k": 1.5, "robust_z_threshold": 3.5,
                       "keep_policy": args.keep, "impute": args.impute,
                       "unit_dimensions": UNIT_FACTORS,
                       "workorder": workorder}, fh, ensure_ascii=False, indent=2)
        with open(os.path.join(args.out, "quality_report.md"), "w", encoding="utf-8") as fh:
            fh.write(_markdown(report, consistency))
        log.append(f"rows_out={len(kept_rows)} dropped={len(dropped_rows)} consistency_pass={all_pass}")
        with open(os.path.join(args.out, "run_log.txt"), "w", encoding="utf-8") as fh:
            fh.write("\n".join(log) + "\n")

    print(json.dumps({"status": report["status"], "rows_in": len(rows), "rows_out": len(kept_rows),
                      "duplicate_groups": len(dup_groups), "conversions": len(conversions),
                      "consistency_pass": all_pass}, ensure_ascii=False))
    return 0 if all_pass else 1


def _check(name, actual, expected):
    return {"name": name, "actual": actual, "expected": expected, "pass": actual == expected}


def _markdown(report, consistency) -> str:
    L = []
    L.append(f"# 数据质量报告\n")
    L.append(f"- 生成时间：{report['generated_at']}")
    L.append(f"- 输入：`{report['input']['path']}` sha256 `{report['input']['sha256'][:16]}…`，编码 `{report['input']['encoding']}`，分隔符 `{report['input']['delimiter']!r}`")
    L.append(f"- 行数：输入 {report['input']['rows_in']} → 输出 {report['output']['rows_out']}（丢弃重复 {report['output']['rows_dropped']}）")
    L.append(f"- 主键：`{report['primary_key']['field']}`" + ("（推断）" if report["primary_key"]["inferred"] else ""))
    L.append(f"- 一致性自检：{'**通过**' if consistency['all_pass'] else '**未通过（CONSISTENCY_FAILED）**'}\n")
    L.append("## 字段级问题清单\n")
    L.append("| 字段 | 类型 | 单位 | 缺失率 | 缺失分类 | 异常数 | 转换/说明 |")
    L.append("|---|---|---|---|---|---|---|")
    for h, r in report["fields"].items():
        kinds = ", ".join(f"{k}={v}" for k, v in r["missing_kind"].items() if k.startswith("missing")) or "-"
        L.append(f"| `{h}` | {r['dtype']} | {r['unit']} | {r['missing_rate']:.2%} | {kinds} | {r['outlier_n']} | "
                 f"{'全列缺失' if r['all_missing'] else ''} |")
    L.append("\n## 处理动作与影响范围\n")
    L.append(f"- 重复记录：{report['duplicates']['groups']} 组，影响 {report['duplicates']['rows_affected']} 行（完整原值见 `dropped_rows.csv`）")
    L.append(f"- 格式/单位转换：{report['conversions']['n']} 条（明细见 `quality_report.json → conversions`）")
    L.append(f"- 插补：{report['imputation_basis'] if isinstance(report['imputation_basis'], str) else str(len(report['imputation_basis'])) + ' 条（显式开启）'}")
    L.append(f"- 未在字典中声明的字段：{', '.join(report['unknown_semantics']) or '无'}")
    L.append("\n## 异常说明\n")
    if report["issues"]:
        for i in report["issues"]:
            L.append(f"- {i}")
    else:
        L.append("- 无未解释问题；异常值一律保留并标记，未静默删除。")
    L.append("\n## 一致性自检明细\n")
    L.append("| 检查项 | 实际 | 期望 | 结果 |")
    L.append("|---|---|---|---|")
    for c in consistency["checks"]:
        L.append(f"| {c['name']} | {c['actual']} | {c['expected']} | {'pass' if c['pass'] else 'FAIL'} |")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    sys.exit(main())
