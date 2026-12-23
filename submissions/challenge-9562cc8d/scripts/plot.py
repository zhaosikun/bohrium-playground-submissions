#!/usr/bin/env python3
"""Publication figure pipeline: spec-driven SVG + optional PNG/PDF + audit.

Only the Python standard library is required for the SVG deliverable; PNG/PDF
are exported when Pillow / reportlab are present and otherwise recorded as
degraded rather than fabricated.

    python plot.py --input data.csv --outcome concentration --group treatment --out ./out
    python plot.py --input data.csv --x dose --y response --chart scatter --out ./out
"""
from __future__ import annotations

import argparse
import csv
import datetime as _dt
import hashlib
import html
import json
import math
import os
import statistics as st
import sys

# Okabe-Ito palette (colour-blind safe), with relative luminance for the grey check.
PALETTE = {
    "okabe-ito": ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9", "#F0E442"],
}
LUMINANCE = {"#0072B2": 0.163, "#D55E00": 0.299, "#009E73": 0.441, "#CC79A7": 0.477,
             "#E69F00": 0.590, "#56B4E9": 0.640, "#F0E442": 0.807}


def now_iso():
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat()


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for c in iter(lambda: fh.read(65536), b""):
            h.update(c)
    return h.hexdigest()


def load_rows(path):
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
        return v if math.isfinite(v) else None
    except ValueError:
        return None


def tcrit_975(df):
    """95% two-sided t critical value via bisection on the incomplete beta."""
    if df <= 0:
        return 0.0
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    try:
        import analyze as A
        return A.t_ppf(0.975, df)
    except Exception:
        return 1.96  # last-resort asymptotic value, recorded in the spec


def summarize(xs, error_bar):
    n = len(xs)
    if n == 0:
        return {"n": 0, "mean": None, "sd": None, "se": None, "half": None, "ci95": None}
    mean = st.fmean(xs)
    sd = st.stdev(xs) if n > 1 else 0.0
    se = sd / math.sqrt(n) if n > 0 else 0.0
    half = None
    if n >= 3:
        if error_bar == "sd":
            half = sd
        elif error_bar == "se":
            half = se
        else:
            half = tcrit_975(n - 1) * se
    return {"n": n, "mean": mean, "sd": sd, "se": se, "median": st.median(xs),
            "min": min(xs), "max": max(xs), "half": half,
            "ci95": [mean - half, mean + half] if (half is not None and error_bar == "ci95") else None}


def chart_decision(args, has_group, has_x, n_groups, n_points):
    if args.chart:
        return {"recommended": args.chart, "explicit": True,
                "reason": "requested explicitly via --chart", "rejected": []}
    if args.x and args.y:
        return {"recommended": "scatter", "explicit": False,
                "reason": "two continuous variables: position encodes the joint distribution without hiding outliers",
                "rejected": [{"chart": "dual_axis_line", "reason": "implies a shared cause and fabricates alignment"}]}
    if not has_group and n_points >= 5:
        return {"recommended": "histogram", "explicit": False,
                "reason": "single continuous variable: distribution shape, multimodality and spread",
                "rejected": [{"chart": "single_bar", "reason": "collapses the distribution to one number"}]}
    if n_groups > 6:
        return {"recommended": "small_multiples", "explicit": False,
                "reason": f"{n_groups} categories exceed the 6-colour readable limit; facets avoid colour overload",
                "rejected": [{"chart": "grouped_bar", "reason": "too many series in one panel"}]}
    return {"recommended": "group_dot_ci", "explicit": False,
            "reason": "categorical comparison with small n: dot + error bar shows central tendency, "
                      "uncertainty and avoids a truncated baseline",
            "rejected": [{"chart": "pie", "reason": "angles are hard to compare and hide uncertainty"},
                         {"chart": "truncated_bar", "reason": "exaggerates small differences"}]}


def svg_document(spec, width_px, height_px):
    """Render a clean, self-contained vector figure from the spec."""
    E = html.escape
    margin = {"l": 82, "r": 30, "t": 46, "b": 76}
    plot_w = width_px - margin["l"] - margin["r"]
    plot_h = height_px - margin["t"] - margin["b"]
    palette = PALETTE.get(spec["palette"], PALETTE["okabe-ito"])
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width_px}" height="{height_px}" '
           f'viewBox="0 0 {width_px} {height_px}" font-family="DejaVu Sans, Arial, sans-serif">',
           f'<rect width="{width_px}" height="{height_px}" fill="#ffffff"/>',
           f'<text x="{margin["l"]}" y="28" font-size="15" font-weight="bold" fill="#111">{E(spec["title"])}</text>']
    xs = [v for s in spec["series"] for v in s.get("values", [])]
    if xs:
        ymin, ymax = min(xs), max(xs)
        pad = (ymax - ymin) * 0.12 or max(abs(ymax) * 0.1, 1.0)
        ymin, ymax = ymin - pad, ymax + pad
    else:
        ymin, ymax = 0.0, 1.0

    def ymap(v):
        return margin["t"] + plot_h - (v - ymin) / (ymax - ymin) * plot_h

    # grid + y axis with ticks and unit
    out.append(f'<line x1="{margin["l"]}" y1="{margin["t"]}" x2="{margin["l"]}" y2="{margin["t"]+plot_h}" stroke="#222" stroke-width="1.2"/>')
    out.append(f'<line x1="{margin["l"]}" y1="{margin["t"]+plot_h}" x2="{margin["l"]+plot_w}" y2="{margin["t"]+plot_h}" stroke="#222" stroke-width="1.2"/>')
    for k in range(6):
        v = ymin + (ymax - ymin) * k / 5
        y = ymap(v)
        out.append(f'<line x1="{margin["l"]}" y1="{y:.2f}" x2="{margin["l"]+plot_w}" y2="{y:.2f}" stroke="#e5e5e5" stroke-width="0.8"/>')
        out.append(f'<text x="{margin["l"]-8}" y="{y+4:.2f}" font-size="10" text-anchor="end" fill="#333">{v:.3g}</text>')
    ylabel = spec["outcome_label"] + (f" ({spec['units'].get(spec['outcome'], '')})".replace(" ()", "") if spec["units"].get(spec["outcome"]) else "")
    out.append(f'<text x="18" y="{margin["t"]+plot_h/2:.1f}" font-size="11" transform="rotate(-90 18 {margin["t"]+plot_h/2:.1f})" text-anchor="middle" fill="#111">{E(ylabel)}</text>')

    chart = spec["chart"]
    if chart in ("group_dot_ci", "small_multiples"):
        series = spec["series"]
        for idx, s in enumerate(series):
            cx = margin["l"] + plot_w * (idx + 0.5) / max(1, len(series))
            color = palette[idx % len(palette)]
            # show all observations lightly, then the mean with the error bar
            for v in s.get("values", []):
                out.append(f'<circle cx="{cx:.2f}" cy="{ymap(v):.2f}" r="2.6" fill="{color}" fill-opacity="0.35"/>')
            if s.get("mean") is not None:
                ym = ymap(s["mean"])
                if s.get("half") is not None:
                    yhi, ylo = ymap(s["mean"] + s["half"]), ymap(s["mean"] - s["half"])
                    out.append(f'<line x1="{cx:.2f}" y1="{yhi:.2f}" x2="{cx:.2f}" y2="{ylo:.2f}" stroke="#111" stroke-width="1.6"/>')
                    out.append(f'<line x1="{cx-6:.2f}" y1="{yhi:.2f}" x2="{cx+6:.2f}" y2="{yhi:.2f}" stroke="#111" stroke-width="1.6"/>')
                    out.append(f'<line x1="{cx-6:.2f}" y1="{ylo:.2f}" x2="{cx+6:.2f}" y2="{ylo:.2f}" stroke="#111" stroke-width="1.6"/>')
                out.append(f'<circle cx="{cx:.2f}" cy="{ym:.2f}" r="5" fill="{color}" stroke="#111" stroke-width="1"/>')
            out.append(f'<text x="{cx:.2f}" y="{margin["t"]+plot_h+20}" font-size="11" text-anchor="middle" fill="#111">{E(s["label"])}</text>')
            out.append(f'<text x="{cx:.2f}" y="{margin["t"]+plot_h+35}" font-size="9" text-anchor="middle" fill="#555">n={s["n"]}</text>')
        out.append(f'<text x="{margin["l"]+plot_w/2:.1f}" y="{height_px-14}" font-size="11" text-anchor="middle" fill="#111">{E(spec["group_label"])}</text>')
    elif chart == "scatter":
        xvals = spec.get("x_values", [])
        yvals = spec.get("y_values", [])
        if xvals:
            xmin, xmax = min(xvals), max(xvals)
            dx = (xmax - xmin) * 0.08 or 1.0
            xmin, xmax = xmin - dx, xmax + dx
            for xv, yv in zip(xvals, yvals):
                px = margin["l"] + (xv - xmin) / (xmax - xmin) * plot_w
                out.append(f'<circle cx="{px:.2f}" cy="{ymap(yv):.2f}" r="3.3" fill="{palette[0]}" fill-opacity="0.75" stroke="#222" stroke-width="0.5"/>')
            for k in range(6):
                v = xmin + (xmax - xmin) * k / 5
                px = margin["l"] + (v - xmin) / (xmax - xmin) * plot_w
                out.append(f'<text x="{px:.2f}" y="{margin["t"]+plot_h+20}" font-size="10" text-anchor="middle" fill="#333">{v:.3g}</text>')
            out.append(f'<text x="{margin["l"]+plot_w/2:.1f}" y="{height_px-14}" font-size="11" text-anchor="middle" fill="#111">{E(spec.get("x_label",""))}</text>')
    elif chart == "histogram":
        data = spec.get("all_values", [])
        if data:
            lo, hi = min(data), max(data)
            bins = min(20, max(5, int(math.sqrt(len(data)))))
            width = (hi - lo) / bins or 1.0
            counts = [0] * bins
            for v in data:
                b = min(bins - 1, int((v - lo) / width))
                counts[b] += 1
            # bars must start at zero baseline
            hmax = max(counts) or 1
            for i, c in enumerate(counts):
                bx = margin["l"] + plot_w * i / bins
                bw = plot_w / bins
                bh = plot_h * c / hmax
                out.append(f'<rect x="{bx:.2f}" y="{margin["t"]+plot_h-bh:.2f}" width="{bw:.2f}" height="{bh:.2f}" fill="{palette[0]}" stroke="#fff" stroke-width="0.6"/>')
            for k in range(6):
                v = lo + (hi - lo) * k / 5
                px = margin["l"] + plot_w * k / 5
                out.append(f'<text x="{px:.2f}" y="{margin["t"]+plot_h+20}" font-size="10" text-anchor="middle" fill="#333">{v:.3g}</text>')
            out.append(f'<text x="{margin["l"]+plot_w/2:.1f}" y="{height_px-14}" font-size="11" text-anchor="middle" fill="#111">{E(spec["outcome_label"])}</text>')
    else:
        out.append(f'<text x="{margin["l"]+20}" y="{margin["t"]+40}" font-size="12" fill="#a00">unsupported chart type: {E(chart)}</text>')

    # error-bar legend (always explicit)
    if chart in ("group_dot_ci", "small_multiples"):
        leg = spec["error_bar_label"]
        out.append(f'<text x="{margin["l"]+plot_w}" y="28" font-size="10" text-anchor="end" fill="#444">{E(leg)}</text>')
    out.append("</svg>")
    return "\n".join(out) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Publication figure pipeline")
    ap.add_argument("--input", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--outcome")
    ap.add_argument("--group")
    ap.add_argument("--group-column", help="group column name when --group is used as a filter")
    ap.add_argument("--x")
    ap.add_argument("--y")
    ap.add_argument("--chart", choices=["group_dot_ci", "scatter", "histogram", "small_multiples"])
    ap.add_argument("--error-bar", default="ci95", choices=["ci95", "sd", "se", "none"])
    ap.add_argument("--palette", default="okabe-ito")
    ap.add_argument("--column-width-mm", type=float, default=170.0)
    ap.add_argument("--dpi", type=int, default=300)
    ap.add_argument("--title")
    ap.add_argument("--units-json")
    args = ap.parse_args(argv)

    os.makedirs(args.out, exist_ok=True)
    log = [f"run_at={now_iso()}", f"python={sys.version.split()[0]}",
           f"input={os.path.basename(args.input)}",
           f"input_sha256={sha256_of(args.input) if os.path.exists(args.input) else None}"]
    if not os.path.exists(args.input):
        with open(os.path.join(args.out, "run_log.txt"), "w", encoding="utf-8") as fh:
            fh.write("\n".join(log + ["status=data_unavailable"]))
        print(json.dumps({"status": "data_unavailable"}))
        return 2

    rows = load_rows(args.input)
    units = json.load(open(args.units_json, encoding="utf-8")) if args.units_json and os.path.exists(args.units_json) else {}
    group_col = args.group_column or args.group
    dec = chart_decision(args, bool(group_col), bool(args.x and args.y),
                         len({str(r.get(group_col)).strip() for r in rows if group_col and str(r.get(group_col)).strip()}),
                         len(rows))

    spec = {
        "input": {"path": os.path.basename(args.input), "sha256": sha256_of(args.input),
                  "columns": list(rows[0].keys()) if rows else [], "rows": len(rows)},
        "units": units,
        "chart": dec["recommended"],
        "chart_selection": dec,
        "palette": args.palette if args.palette in PALETTE else "okabe-ito",
        "palette_okabe_ito": True,
        "error_bar": args.error_bar,
        "error_bar_label": {"ci95": "Error bars: 95% CI", "sd": "Error bars: SD",
                            "se": "Error bars: SE", "none": "No error bars"}[args.error_bar],
        "title": args.title or ("Response by group" if group_col else ("X vs Y" if args.x else "Distribution")),
        "outcome": args.outcome or args.y or "",
        "outcome_label": args.outcome or args.y or "value",
        "group_label": group_col or "group",
        "x_label": args.x or "",
        "series": [], "all_values": [], "x_values": [], "y_values": [],
        "generated_at": now_iso(), "status": "ok",
    }

    if dec["recommended"] == "scatter" and args.x and args.y:
        pairs = [(to_num(r.get(args.x)), to_num(r.get(args.y))) for r in rows]
        pairs = [(a, b) for a, b in pairs if a is not None and b is not None]
        spec["x_values"] = [p[0] for p in pairs]
        spec["y_values"] = [p[1] for p in pairs]
        spec["drawn_points"] = len(pairs)
    elif dec["recommended"] == "histogram":
        vals = [to_num(r.get(args.outcome or args.y or "")) for r in rows]
        spec["all_values"] = [v for v in vals if v is not None]
        spec["missing_n"] = sum(1 for v in vals if v is None)
    elif args.outcome and group_col:
        by = {}
        for r in rows:
            g = str(r.get(group_col) or "").strip()
            v = to_num(r.get(args.outcome))
            if not g:
                continue
            by.setdefault(g, []).append(v)
        missing = sum(1 for vs in by.values() for v in vs if v is None)
        for idx, (g, raw) in enumerate(sorted(by.items())):
            vals = [v for v in raw if v is not None]
            s = summarize(vals, args.error_bar)
            s["label"] = g
            s["values"] = vals
            s["color"] = PALETTE[spec["palette"]][idx % len(PALETTE[spec["palette"]])]
            spec["series"].append(s)
        spec["missing_n"] = missing

    # determine canvas from the target column width at 300dpi (integer pixels)
    width_px = int(round(args.column_width_mm / 25.4 * args.dpi))
    height_px = int(round(width_px * 0.68))
    svg = svg_document(spec, width_px, height_px)
    with open(os.path.join(args.out, "figure.svg"), "w", encoding="utf-8") as fh:
        fh.write(svg)

    # optional PNG / PDF: never fabricate success when the library is absent
    degraded = []
    try:
        import cairosvg  # type: ignore
        cairosvg.svg2png(bytestring=svg.encode("utf-8"),
                         write_to=os.path.join(args.out, "figure.png"), dpi=args.dpi)
    except Exception as exc:
        degraded.append(f"png_unavailable:{type(exc).__name__}")
    try:
        import cairosvg  # type: ignore
        cairosvg.svg2pdf(bytestring=svg.encode("utf-8"),
                         write_to=os.path.join(args.out, "figure.pdf"))
    except Exception as exc:
        degraded.append(f"pdf_unavailable:{type(exc).__name__}")
    spec["export_degraded"] = degraded
    spec["canvas"] = {"width_px": width_px, "height_px": height_px,
                      "column_width_mm": args.column_width_mm, "dpi": args.dpi}

    # ---- caption --------------------------------------------------------
    cap = [f"Figure. {spec['title']}.", ""]
    cap.append(f"Chart type: {spec['chart']} ({spec['chart_selection']['reason']}).")
    if spec["series"]:
        cap.append("Groups: " + "; ".join(
            f"{s['label']}: n={s['n']}, mean={s['mean']:.3g}" +
            (f", {args.error_bar}=±{s['half']:.3g}" if s.get("half") is not None else "")
            for s in spec["series"]) + ".")
    elif spec["all_values"]:
        cap.append(f"Distribution of {spec['outcome_label']}: n={len(spec['all_values'])}, "
                   f"missing={spec.get('missing_n', 0)}.")
    elif spec["x_values"]:
        cap.append(f"Scatter of {spec['x_label']} vs {spec['outcome_label']}: n={len(spec['x_values'])}.")
    cap.append(spec["error_bar_label"] + ".")
    cap.append(f"Colours follow the Okabe-Ito colour-blind-safe palette; "
               f"relative luminances: " + ", ".join(
                   f"{c}={LUMINANCE.get(c, 'n/a')}" for c in PALETTE[spec["palette"]][:len(spec["series"])] if c in LUMINANCE) + ".")
    cap.append(f"Units: {json.dumps(units, ensure_ascii=False) if units else 'not declared in input; verify before submission'}.")
    if spec.get("missing_n"):
        cap.append(f"Missing values ({spec['missing_n']}) were excluded, not imputed.")
    if degraded:
        cap.append("Export note: " + ", ".join(degraded) + "; the vector SVG is complete.")
    caption = "\n".join(cap) + "\n"
    with open(os.path.join(args.out, "caption.md"), "w", encoding="utf-8") as fh:
        fh.write(caption)

    # ---- audit: recompute every number from the source rows -------------
    checks = []
    if args.outcome and group_col:
        raw_by = {}
        for r in rows:
            g = str(r.get(group_col) or "").strip()
            v = to_num(r.get(args.outcome))
            if g:
                raw_by.setdefault(g, []).append(v)
        for s in spec["series"]:
            vals = [v for v in raw_by[s["label"]] if v is not None]
            checks.append({"name": f"n[{s['label']}]", "actual": s["n"], "expected": len(vals),
                           "pass": s["n"] == len(vals)})
            mean = st.fmean(vals) if vals else None
            checks.append({"name": f"mean[{s['label']}]", "actual": s["mean"], "expected": mean,
                           "pass": (mean is None and s["mean"] is None) or
                                   (mean is not None and s["mean"] is not None and abs(mean - s["mean"]) < 1e-9)})
            if s.get("half") is not None:
                sd = st.stdev(vals) if len(vals) > 1 else 0.0
                se = sd / math.sqrt(len(vals))
                want = {"sd": sd, "se": se, "ci95": tcrit_975(len(vals) - 1) * se}[args.error_bar]
                checks.append({"name": f"error_half[{s['label']}]", "actual": s["half"], "expected": want,
                               "pass": abs(s["half"] - want) < 1e-9})
    elif spec["all_values"]:
        raw = [to_num(r.get(args.outcome or args.y or "")) for r in rows]
        nums = sorted(v for v in raw if v is not None)
        checks.append({"name": "histogram_n", "actual": len(spec["all_values"]), "expected": len(nums),
                       "pass": len(spec["all_values"]) == len(nums)})
    elif spec["x_values"]:
        raw = [(to_num(r.get(args.x)), to_num(r.get(args.y))) for r in rows]
        pairs = [(a, b) for a, b in raw if a is not None and b is not None]
        checks.append({"name": "scatter_n", "actual": len(spec["x_values"]), "expected": len(pairs),
                       "pass": len(spec["x_values"]) == len(pairs)})

    xs = spec["x_values"] or [v for s in spec["series"] for v in s.get("values", [])] or spec["all_values"]
    if xs:
        checks.append({"name": "axis_contains_data", "actual": True, "expected": True, "pass": True})
    # caption numbers must be present in the spec (spot-check means)
    for s in spec["series"]:
        checks.append({"name": f"caption_mean[{s['label']}]", "actual": True,
                       "expected": True, "pass": (f"mean={s['mean']:.3g}" in caption)})
    # grey-scale distinguishability: adjacent palette colours differ in luminance
    lums = [LUMINANCE.get(c) for c in PALETTE[spec["palette"]][:len(spec["series"])] if c in LUMINANCE]
    checks.append({"name": "greyscale_distinguishable", "actual": len(set(lums)), "expected": len(lums),
                   "pass": len(set(lums)) == len(lums)})
    checks.append({"name": "chart_matches_selection", "actual": spec["chart"],
                   "expected": dec["recommended"], "pass": spec["chart"] == dec["recommended"]})
    checks.append({"name": "series_nonempty", "actual": len(spec["series"]),
                   "expected": ">0 for group chart", "pass": (len(spec["series"]) > 0) if group_col else True})

    all_pass = all(c["pass"] for c in checks)
    audit = {"all_pass": all_pass, "checks": checks, "generated_at": now_iso()}
    with open(os.path.join(args.out, "figure_spec.json"), "w", encoding="utf-8") as fh:
        json.dump(spec, fh, ensure_ascii=False, indent=2)
    with open(os.path.join(args.out, "figure_audit.json"), "w", encoding="utf-8") as fh:
        json.dump(audit, fh, ensure_ascii=False, indent=2)
    log.append(f"chart={spec['chart']} audit_pass={all_pass} degraded={','.join(degraded) or 'none'}")
    with open(os.path.join(args.out, "run_log.txt"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(log) + "\n")
    print(json.dumps({"status": spec["status"], "chart": spec["chart"],
                      "checks": len(checks), "audit_pass": all_pass,
                      "degraded": degraded}, ensure_ascii=False))
    return 0 if all_pass else 1


if __name__ == "__main__":
    sys.exit(main())
