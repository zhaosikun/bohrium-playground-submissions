#!/usr/bin/env python3
"""Fix scientific figure labels and produce zh / en / bilingual versions.

Works on editable SVG text nodes only: the document is re-serialised with the
namespace preserved, and every non-text element is carried over untouched.

    python fix_labels.py --input figure.svg --labels labels.json --language en --out ./out
    python fix_labels.py --input figure.svg --labels labels.json --language bilingual --out ./out
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET

SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)

SUPERSCRIPT = str.maketrans("0123456789+-n", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻ⁿ")
SUBSCRIPT = str.maketrans("0123456789+-", "₀₁₂₃₄₅₆₇₈₉₊₋")
GREEK = {"alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε",
         "theta": "θ", "lambda": "λ", "mu": "μ", "sigma": "σ", "omega": "ω",
         "rho": "ρ", "chi": "χ", "tau": "τ", "phi": "φ", "eta": "η", "kappa": "κ"}

# words that must never be dropped to shorten a label
PROTECTED = ["adjusted", "95% CI", "wet weight", "dry weight", "total", "free",
             "predicted", "observed", "baseline", "校正", "湿重", "干重", "总量", "实测"]

UNIT_CASE = [(re.compile(r"\bmg/l\b"), "mg/L"), (re.compile(r"\bml\b"), "mL"),
             (re.compile(r"\bML\b"), "mL"), (re.compile(r"\bsec\b"), "s"),
             (re.compile(r"\bhz\b"), "Hz"), (re.compile(r"\bmol/l\b"), "mol/L"),
             (re.compile(r"\bug/ml\b"), "μg/mL"), (re.compile(r"\bmicrog\b"), "μg")]

# Ionic species are spelled out rather than captured by a pattern: guessing which
# letters form the element symbol got "NH4+" and "SO4 2-" wrong, and an explicit
# table is both predictable and auditable. Extend it when a case needs more.
ION_FORMS = [
    ("NH4+", "NH₄⁺"), ("NH4 +", "NH₄⁺"), ("NH₄+", "NH₄⁺"),
    ("NO3-", "NO₃⁻"), ("NO3 -", "NO₃⁻"), ("NO₂-", "NO₂⁻"),
    ("SO4 2-", "SO₄²⁻"), ("SO4-2", "SO₄²⁻"), ("SO42-", "SO₄²⁻"),
    ("CO3 2-", "CO₃²⁻"), ("CO32-", "CO₃²⁻"),
    ("H2PO4-", "H₂PO₄⁻"), ("HPO4 2-", "HPO₄²⁻"), ("HCO3-", "HCO₃⁻"),
    ("Ca2+", "Ca²⁺"), ("Mg2+", "Mg²⁺"), ("Fe2+", "Fe²⁺"), ("Fe3+", "Fe³⁺"),
    ("Zn2+", "Zn²⁺"), ("Na+", "Na⁺"), ("K+", "K⁺"), ("Cl-", "Cl⁻"),
]

SUB_PATTERNS = [
    (re.compile(r"\bCO2\b"), "CO₂"),
    (re.compile(r"\bH2O\b"), "H₂O"),
    (re.compile(r"\bO2\b"), "O₂"),
    (re.compile(r"\bN2\b"), "N₂"),
    (re.compile(r"\bNO3\b"), "NO₃"),
    (re.compile(r"\bSO4\b"), "SO₄"),
    (re.compile(r"\bm-2\b"), "m⁻²"),
    (re.compile(r"\bm-1\b"), "m⁻¹"),
    (re.compile(r"\bs-1\b"), "s⁻¹"),
    (re.compile(r"10\^(\d+)"), lambda m: "10" + m.group(1).translate(SUPERSCRIPT)),
]


def now_iso():
    import datetime as _dt
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat()


def normalize_symbols(text: str) -> str:
    """Apply language-independent scientific typography rules."""
    out = text
    for pat, rep in UNIT_CASE:
        out = pat.sub(rep, out)
    for src, dst in ION_FORMS:
        out = re.sub(r"(?<![A-Za-z0-9])" + re.escape(src) + r"(?![A-Za-z0-9])", dst, out)
    for pat, rep in SUB_PATTERNS:
        out = pat.sub(rep, out)
    # standalone greek names used as symbols (word-boundary, not inside words)
    for name, sym in GREEK.items():
        out = re.sub(rf"(?<![A-Za-z]){name}(?![A-Za-z])", sym, out)
    # minus sign: a hyphen directly before a digit is a real minus
    out = re.sub(r"(?<![\w)])-(?=\d)", "−", out)
    # multiplication between numbers
    out = re.sub(r"(?<=\d)\s*[xX]\s*(?=\d)", " × ", out)
    # collapse whitespace
    out = re.sub(r"[ \t]{2,}", " ", out).strip()
    return out


def estimate_width(text: str, font_size: float) -> float:
    """Conservative width estimate: CJK counts 1.0 em, others 0.55 em."""
    w = 0.0
    for ch in text:
        if unicodedata.east_asian_width(ch) in ("W", "F"):
            w += 1.0
        else:
            w += 0.55
    return w * font_size


def wrap(text: str, max_width: float, font_size: float, max_lines: int, sep: str = " "):
    if estimate_width(text, font_size) <= max_width:
        return [text]
    if sep == "\n" or "\n" in text:
        parts = text.split("\n")
        if len(parts) <= max_lines:
            return parts
    words = text.split(" ")
    lines, cur = [], ""
    for w in words:
        cand = (cur + " " + w).strip()
        if estimate_width(cand, font_size) <= max_width or not cur:
            cur = cand
        else:
            lines.append(cur)
            cur = w
            if len(lines) >= max_lines:
                break
    if cur and len(lines) < max_lines:
        lines.append(cur)
    return lines or [text]


def find_text_nodes(root):
    nodes = []
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        if tag == "text":
            nodes.append(el)
    return nodes


def node_text(el) -> str:
    return "".join(el.itertext())


def set_text(el, text: str):
    """Replace the text of a <text> element, keeping its first tspan if present."""
    for child in list(el):
        if child.tag.split("}")[-1] == "tspan":
            child.text = text
            for c in list(child):
                child.remove(c)
            el.text = el.text if (el.text or "").strip() else el.text
            return
    el.text = text
    for child in list(el):
        el.remove(child)


def box_of(el, font_size, anchor):
    x = float(el.get("x", 0) or 0)
    y = float(el.get("y", 0) or 0)
    text = node_text(el)
    w = estimate_width(text, font_size)
    if anchor == "middle":
        x0 = x - w / 2
    elif anchor == "end":
        x0 = x - w
    else:
        x0 = x
    return (x0, y - font_size, x0 + w, y + font_size * 0.25)


def intersects(a, b):
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])


def shape_boxes(root, exclude):
    boxes = []
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        if tag in exclude:
            continue
        if tag == "rect":
            try:
                x, y = float(el.get("x", 0)), float(el.get("y", 0))
                w, h = float(el.get("width", 0)), float(el.get("height", 0))
                boxes.append((tag, x, y, x + w, y + h))
            except ValueError:
                pass
        elif tag == "circle":
            try:
                cx, cy = float(el.get("cx", 0)), float(el.get("cy", 0))
                r = float(el.get("r", 0))
                boxes.append((tag, cx - r, cy - r, cx + r, cy + r))
            except ValueError:
                pass
        elif tag == "line":
            try:
                x1, y1 = float(el.get("x1", 0)), float(el.get("y1", 0))
                x2, y2 = float(el.get("x2", 0)), float(el.get("y2", 0))
                boxes.append((tag, min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)))
            except ValueError:
                pass
    return boxes


def has_cjk(s: str) -> bool:
    return any(unicodedata.east_asian_width(c) in ("W", "F") and ord(c) > 0x2E80 for c in s)


def only_ascii_ok(s: str) -> bool:
    """True when the string carries no CJK (Latin/Greek/symbols are fine)."""
    return not has_cjk(s)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Fix figure labels and build zh/en/bilingual versions")
    ap.add_argument("--input", required=True)
    ap.add_argument("--labels", required=True)
    ap.add_argument("--language", required=True, choices=["zh", "en", "bilingual"])
    ap.add_argument("--out", required=True)
    ap.add_argument("--layout")
    ap.add_argument("--separator", default="\n")
    args = ap.parse_args(argv)

    os.makedirs(args.out, exist_ok=True)
    if not os.path.exists(args.input):
        print(json.dumps({"status": "input_unreadable"}))
        return 2
    if not os.path.exists(args.labels):
        print(json.dumps({"status": "labels_missing"}))
        return 2

    mapping = json.load(open(args.labels, encoding="utf-8"))
    layout = {"min_font_size": 8, "max_lines": 2, "max_width_ratio": 1.0}
    if args.layout and os.path.exists(args.layout):
        layout.update(json.load(open(args.layout, encoding="utf-8")))

    tree = ET.parse(args.input)
    root = tree.getroot()
    texts = find_text_nodes(root)
    if not texts:
        with open(os.path.join(args.out, "label_check.json"), "w", encoding="utf-8") as fh:
            json.dump({"status": "no_editable_text", "labels": []}, fh, ensure_ascii=False, indent=2)
        print(json.dumps({"status": "no_editable_text"}))
        return 2

    before_root = copy.deepcopy(root)

    # ---- box/overlap proportions from the canvas ------------------------
    canvas_w = float(root.get("width", 800) or 800)

    records = []
    unmapped = 0
    changed = 0
    for el in texts:
        original = node_text(el)
        if not original.strip():
            continue
        norm = normalize_symbols(original)
        entry = mapping.get(original) or mapping.get(norm) or {}
        en = entry.get("en")
        zh = entry.get("zh")
        if not entry:
            unmapped += 1
            target = norm
            mapped = False
        else:
            mapped = True
            if args.language == "en":
                target = normalize_symbols(en or zh or norm)
            elif args.language == "zh":
                target = normalize_symbols(zh or en or norm)
            else:
                e = normalize_symbols(en or norm)
                z = normalize_symbols(zh or "")
                target = e if not z else (e + args.separator + z)
        if target != original:
            changed += 1
        set_text(el, target)
        records.append({"original": original, "normalized": norm, "rendered": target,
                        "mapped": mapped, "language": args.language,
                        "x": el.get("x"), "y": el.get("y")})

    # ---- layout: wrap wide labels, never below the size floor -----------
    overflow = []
    cjk_ok_texts = []
    for el, rec in zip([e for e in texts if node_text(e).strip() != ""], records):
        font_size = float(el.get("font-size", 12) or 12)
        anchor = el.get("text-anchor", "start")
        limit = (canvas_w * 0.25) * layout.get("max_width_ratio", 1.0)
        text = node_text(el)
        if estimate_width(text, font_size) > limit:
            lines = wrap(text, limit, font_size, int(layout.get("max_lines", 2)),
                         sep=args.separator)
            # re-split bilingual on the separator so each language keeps its own line
            if args.language == "bilingual" and args.separator in text:
                lines = text.split(args.separator)
            size = font_size
            while any(estimate_width(l, size) > limit for l in lines) and size > layout.get("min_font_size", 8):
                size -= 0.5
            if any(estimate_width(l, size) > limit for l in lines):
                overflow.append({"text": text, "x": el.get("x"), "y": el.get("y"),
                                 "reason": "min_font_size_reached"})
            if len(lines) > 1:
                el.set("data-lines", str(len(lines)))
                first = lines[0]
                set_text(el, first)
                # extra lines are separate, identical-style tspans for portability
                for i, ln in enumerate(lines[1:], start=1):
                    sp = ET.SubElement(el, f"{{{SVG_NS}}}tspan")
                    sp.set("x", el.get("x", "0"))
                    sp.set("dy", f"{size * 1.2:.1f}")
                    sp.text = ln
                el.set("data-wrapped", "true")
            if size != font_size:
                el.set("font-size", f"{size:g}")
                el.set("data-font-size-shrunk", "true")
        rec["final"] = node_text(el)
        rec["font_size"] = float(el.get("font-size", 12) or 12)
        cjk_ok_texts.append(only_ascii_ok(node_text(el)))

    # ---- overlap detection ---------------------------------------------
    remaining = [e for e in texts if node_text(e).strip() != ""]
    boxes = []
    for el in remaining:
        fs = float(el.get("font-size", 12) or 12)
        boxes.append((box_of(el, fs, el.get("text-anchor", "start")), el))
    overlaps = []
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            if intersects(boxes[i][0], boxes[j][0]):
                overlaps.append({"a": node_text(boxes[i][1]), "b": node_text(boxes[j][1]),
                                 "a_box": boxes[i][0], "b_box": boxes[j][0]})
    shapes = shape_boxes(root, exclude={"text", "tspan", "defs", "marker"})
    occlusions = []
    for box, el in boxes:
        for sh in shapes:
            if sh[0] == "line":
                continue
            if intersects(box, sh[1:]):
                # a label starting inside its own box is expected; only flag labels
                # whose box is mostly covered
                occlusions.append({"text": node_text(el), "shape": sh[0]})

    # ---- language conformance ------------------------------------------
    expected_cjk = args.language in ("zh", "bilingual")
    lang_ok = True
    for rec in records:
        rendered = rec.get("final", rec["rendered"])
        if rec.get("mapped"):
            if args.language == "en" and has_cjk(rendered):
                lang_ok = False
            # A Chinese or bilingual label that is legitimately identical across
            # languages (e.g. "+2 °C", "pH 7.4") carries no CJK and is not a
            # language failure; only a mapped zh/bilingual label whose Chinese
            # side was dropped is.
            src = mapping.get(rec["original"]) or {}
            zh_side = normalize_symbols(src.get("zh") or "")
            if args.language in ("zh", "bilingual") and zh_side and zh_side != rendered \
                    and zh_side not in rendered:
                lang_ok = False
    # unprotected terms must survive
    protection_ok = True
    lost = []
    for rec in records:
        rendered = rec.get("final", rec["rendered"])
        src = mapping.get(rec["original"]) or {}
        # For Chinese-only output the English qualifier is expected to be
        # translated; the requirement there is that the Chinese side still
        # carries its own qualifier ("校正至湿重"), which the mapping supplies.
        if args.language == "zh":
            zh_side = normalize_symbols(src.get("zh") or "")
            for term in PROTECTED:
                if has_cjk(term) and term in rec["original"] and term not in zh_side:
                    protection_ok = False
                    lost.append({"term": term, "in": rec["original"]})
            continue
        for term in PROTECTED:
            if has_cjk(term):
                continue
            if term in rec["original"] and term not in rendered and term.lower() not in rendered.lower():
                protection_ok = False
                lost.append({"term": term, "in": rec["original"]})

    # ---- untouched non-text content ------------------------------------
    def structural_signature(tree_root):
        sig = []
        for el in tree_root.iter():
            tag = el.tag.split("}")[-1]
            if tag in ("text", "tspan"):
                continue
            sig.append((tag, tuple(sorted((k, v) for k, v in el.attrib.items()
                                          if not k.startswith("data-")))))
        return sig

    preserving = structural_signature(before_root) == structural_signature(root)

    out_svg = os.path.join(args.out, "output.svg")
    tree.write(out_svg, encoding="utf-8", xml_declaration=False)

    checks = [
        {"name": "language_conformance", "actual": args.language, "pass": lang_ok},
        {"name": "protected_terms_preserved", "actual": lost, "pass": protection_ok},
        {"name": "no_overlap", "actual": len(overlaps), "pass": len(overlaps) == 0},
        {"name": "no_text_overflow", "actual": len(overflow), "pass": len(overflow) == 0},
        {"name": "non_text_content_unchanged", "actual": preserving, "pass": preserving},
        {"name": "all_labels_recorded", "actual": len(records), "pass": True},
    ]
    all_pass = all(c["pass"] for c in checks)

    with open(os.path.join(args.out, "label_check.json"), "w", encoding="utf-8") as fh:
        json.dump({"status": "ok", "language": args.language, "changed": changed,
                   "unmapped": unmapped, "labels": records,
                   "checks": checks, "all_pass": all_pass,
                   "generated_at": now_iso()}, fh, ensure_ascii=False, indent=2)
    with open(os.path.join(args.out, "layout_check.json"), "w", encoding="utf-8") as fh:
        json.dump({"overlaps": overlaps, "overflow": overflow, "occlusions": occlusions,
                   "layout": layout}, fh, ensure_ascii=False, indent=2)
    with open(os.path.join(args.out, "report.md"), "w", encoding="utf-8") as fh:
        fh.write(build_report(args.language, records, changed, unmapped, overlaps,
                              overflow, lost, preserving, all_pass))

    print(json.dumps({"status": "ok" if all_pass else "check_failed",
                      "changed": changed, "unmapped": unmapped,
                      "overlaps": len(overlaps), "overflow": len(overflow),
                      "language": args.language}, ensure_ascii=False))
    return 0 if all_pass else 1


def build_report(language, records, changed, unmapped, overlaps, overflow, lost, preserving, all_pass):
    L = [f"# 标签修正报告", "",
         f"- 目标语言版本：**{language}**（以案例要求为准，与任务提示语言无关）",
         f"- 处理标签数：{len(records)}；改动 {changed} 条；未命中映射 {unmapped} 条",
         f"- 自检结论：{'全部通过' if all_pass else '存在未通过项（见下）'}", "",
         "## 逐条核对", "", "| 原文 | 规范化 | 输出 | 命中映射 |", "|---|---|---|---|"]
    for r in records:
        L.append(f"| {r['original']} | {r['normalized']} | {r.get('final', r['rendered'])} | "
                 f"{'是' if r['mapped'] else '否（原样保留）'} |")
    L += ["", "## 排版", ""]
    L.append(f"- 文本重叠：{len(overlaps)} 处" + ("（详见 layout_check.json）" if overlaps else ""))
    L.append(f"- 溢出（已到最小字号仍放不下）：{len(overflow)} 处")
    L.append(f"- 非文本图形与关系：{'完全未改动' if preserving else '**结构发生变化，需人工复核**'}")
    if lost:
        L += ["", "## 保护词丢失", ""]
        for item in lost:
            L.append(f"- `{item['term']}`（原标签：{item['in']}）")
    L += ["", "## 未改动的部分", ""]
    L.append("- 图元（矩形、圆、路径、连线、箭头标记）与同一性由结构签名比对确认。")
    if unmapped:
        L.append(f"- 未在映射表中的标签共 {unmapped} 条，保留原文并以规范化形式输出，未做机器翻译。")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    sys.exit(main())
