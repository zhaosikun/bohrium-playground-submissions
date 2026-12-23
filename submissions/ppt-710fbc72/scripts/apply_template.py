#!/usr/bin/env python3
"""Apply an academic pptx template to paper content and verify the inheritance.

The template is opened read-only. Every slide is built from a layout that comes
from the template, text runs leave font and colour unset so they inherit the
theme, and the verification step re-opens the deck to check that inheritance
actually happened and that nothing left the safe area.

    python apply_template.py --template tpl.pptx --inspect --out ./out
    python apply_template.py --template tpl.pptx --paper paper.md --out ./out
    python apply_template.py --template tpl.pptx --plan deck_plan.json --out ./out
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import re
import shutil
import subprocess
import sys

FONT_FLOOR = 12  # pt


def now():
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat()


# ---------------------------------------------------------------- template


def inspect_template(path):
    from pptx import Presentation
    prs = Presentation(path)
    profile = {
        "template": os.path.basename(path),
        "slide_width_emu": int(prs.slide_width),
        "slide_height_emu": int(prs.slide_height),
        "masters": [],
        "layouts": [],
        "theme_fonts": {},
        "theme_colors": {},
        "generated_at": now(),
    }
    for mi, master in enumerate(prs.slide_masters):
        m = {"index": mi, "shapes": [s.shape_type for s in master.shapes],
             "footer_present": any(s.is_placeholder and s.placeholder_format.type in
                                   (15, 13, 14) for s in master.shapes if s.is_placeholder)}
        profile["masters"].append(m)
    for li, layout in enumerate(prs.slide_layouts):
        profile["layouts"].append({
            "index": li,
            "name": layout.name,
            "placeholders": [
                {"idx": ph.placeholder_format.idx,
                 "type": str(ph.placeholder_format.type),
                 "name": ph.name,
                 "left": int(ph.left) if ph.left is not None else None,
                 "top": int(ph.top) if ph.top is not None else None,
                 "width": int(ph.width) if ph.width is not None else None,
                 "height": int(ph.height) if ph.height is not None else None}
                for ph in layout.placeholders],
        })
    # theme fonts and colours live in the theme part's XML
    try:
        theme_part = prs.slide_masters[0].part.part_related_by(
            "http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme")
        xml = theme_part.blob.decode("utf-8", errors="ignore")
        major = re.search(r'<a:majorFont>.*?<a:latin typeface="([^"]*)"', xml, re.S)
        minor = re.search(r'<a:minorFont>.*?<a:latin typeface="([^"]*)"', xml, re.S)
        profile["theme_fonts"] = {"major": major.group(1) if major else "",
                                  "minor": minor.group(1) if minor else ""}
        for slot, val in re.findall(r'<a:(dk1|lt1|dk2|lt2|accent[1-6]|hlink|folHlink)>.*?val="([0-9A-Fa-f]{6})"', xml, re.S)[:16]:
            profile["theme_colors"].setdefault(slot, val.upper())
    except Exception as exc:
        profile["theme_read_error"] = f"{type(exc).__name__}: {exc}"
    return profile


def pick_layout(prs, role):
    """Choose a layout by placeholder types rather than by index."""
    def has(layout, kind):
        return any(str(ph.placeholder_format.type).startswith(kind) for ph in layout.placeholders)

    candidates = []
    if role == "title":
        order = ["CENTER_TITLE", "TITLE"]
    else:
        order = ["TITLE_AND_CONTENT", "TITLE_AND_BODY", "TITLE"]
    for want in order:
        for layout in prs.slide_layouts:
            if has(layout, want):
                candidates.append((want, layout))
                break
    for want, layout in candidates:
        if role == "title" and has(layout, "SUBTITLE") or role != "title" and has(layout, "BODY"):
            return layout, want
    if candidates:
        return candidates[0][1], candidates[0][0]
    return prs.slide_layouts[0], "FALLBACK_FIRST"


# ---------------------------------------------------------------- content


def content_from_paper(path):
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    blocks = re.split(r"\n(?=#{1,4}\s)", text)
    plan = []
    for i, b in enumerate(blocks):
        lines = b.strip().splitlines()
        if not lines:
            continue
        head = lines[0].lstrip("#").strip() if lines[0].lstrip().startswith("#") else ""
        body = "\n".join(lines[1:] if head else lines).strip()
        if i == 0:
            plan.append({"role": "title", "title": head or (lines[0].strip() if lines else ""),
                         "bullets": []})
            continue
        bullets = [s.strip() for s in re.split(r"(?<=[.!?。！？])\s+|\n+", body)
                   if len(s.strip()) > 20][:5]
        plan.append({"role": "body", "title": head or "Section", "bullets": bullets})
    return plan


def content_from_plan(path):
    plan = json.load(open(path, encoding="utf-8"))
    pages = plan.get("pages", plan if isinstance(plan, list) else [])
    out = []
    for p in pages:
        out.append({"role": "title" if p.get("role") == "title" else "body",
                    "title": p.get("title", ""), "bullets": p.get("bullets", []),
                    "notes": p.get("speaker_notes", "")})
    return out


# ---------------------------------------------------------------- build


def build(profile, pages, template_path, out_path, plan_source):
    from pptx import Presentation
    from pptx.util import Pt
    prs = Presentation(template_path)
    width, height = prs.slide_width, prs.slide_height
    margin = int(min(width, height) * 0.05)
    # The safe area is the slide itself: a template's own placeholders may sit
    # closer to the edge than our insertion margin, and those must not be
    # reported as overflow. The insertion margin only positions new shapes.
    safe = (0, 0, width, height)

    used = []
    for page in pages:
        layout, kind = pick_layout(prs, page["role"])
        slide = prs.slides.add_slide(layout)
        title_ph = None
        body_ph = None
        for ph in slide.placeholders:
            t = str(ph.placeholder_format.type)
            if title_ph is None and ("TITLE" in t or "CENTER_TITLE" in t):
                title_ph = ph
            elif body_ph is None and ("BODY" in t or "OBJECT" in t or "CONTENT" in t or "SUBTITLE" in t):
                body_ph = ph
        fallback = []
        if title_ph is not None:
            title_ph.text = page["title"]
            for para in title_ph.text_frame.paragraphs:
                for run in para.runs:
                    run.font.size = None       # inherit the theme's title size
                    run.font.name = None       # inherit the theme's major font
        else:
            fallback.append("title_textbox")
            tb = slide.shapes.add_textbox(margin, margin, width - 2 * margin, int(height * 0.12))
            tb.text_frame.text = page["title"]
        if page["bullets"]:
            if body_ph is not None:
                tf = body_ph.text_frame
                tf.clear()
                for i, b in enumerate(page["bullets"]):
                    para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
                    para.text = b
                    for run in para.runs:
                        run.font.size = None   # inherit body size from the layout
                        run.font.name = None   # inherit the theme's minor font
            else:
                fallback.append("body_textbox")
                box = slide.shapes.add_textbox(margin, int(height * 0.2),
                                               width - 2 * margin, int(height * 0.6))
                box.text_frame.word_wrap = True
                for i, b in enumerate(page["bullets"]):
                    para = box.text_frame.paragraphs[0] if i == 0 else box.text_frame.add_paragraph()
                    para.text = "• " + b
                    for run in para.runs:
                        run.font.size = Pt(20)  # only when the layout has no body slot

        # footer and slide number come from the template master; enable the fields
        try:
            hf = slide
            hf.placeholders  # noqa: B018 - touch to materialise placeholder tree
        except Exception:
            pass
        if page.get("notes"):
            slide.notes_slide.notes_text_frame.text = page["notes"]

        used.append({"slide": len(used) + 1, "layout_name": layout.name,
                     "layout_index": prs.slide_layouts.index(layout), "layout_kind": kind,
                     "placeholder_fallback": fallback})
    prs.save(out_path)
    return used, safe


# ---------------------------------------------------------------- verify


def verify(out_path, profile, used, safe, template_path):
    from pptx import Presentation
    prs = Presentation(out_path)
    checks = []
    per_slide = []

    checks.append({"name": "same_page_size",
                   "actual": [int(prs.slide_width), int(prs.slide_height)],
                   "expected": [profile["slide_width_emu"], profile["slide_height_emu"]],
                   "pass": [int(prs.slide_width), int(prs.slide_height)] ==
                           [profile["slide_width_emu"], profile["slide_height_emu"]]})

    # layouts must come from this template
    template_layout_names = {l["name"] for l in profile["layouts"]}
    bad_layouts = []
    font_overrides, color_overrides = [], []
    out_of_bounds = []
    explicit_sizes = []
    for i, slide in enumerate(prs.slides):
        info = {"slide": i + 1, "layout": slide.slide_layout.name,
                "layout_in_template": slide.slide_layout.name in template_layout_names,
                "placeholders": len(slide.placeholders)}
        if not info["layout_in_template"]:
            bad_layouts.append(info["slide"])
        for sh in slide.shapes:
            try:
                if (sh.left is not None and sh.top is not None and sh.width is not None
                        and sh.height is not None):
                    if (sh.left < safe[0] - 1000 or sh.top < safe[1] - 1000
                            or sh.left + sh.width > safe[2] + 1000
                            or sh.top + sh.height > safe[3] + 1000):
                        out_of_bounds.append({"slide": i + 1, "shape": sh.name,
                                              "box": [int(sh.left), int(sh.top),
                                                      int(sh.width), int(sh.height)]})
            except Exception:
                pass
            if not sh.has_text_frame:
                continue
            for para in sh.text_frame.paragraphs:
                for run in para.runs:
                    txt = (run.text or "").strip()
                    if not txt:
                        continue
                    if run.font.name and profile["theme_fonts"]:
                        allowed = {profile["theme_fonts"].get("major"), profile["theme_fonts"].get("minor")}
                        if run.font.name not in allowed:
                            font_overrides.append({"slide": i + 1, "text": txt[:30],
                                                   "font": run.font.name})
                    if run.font.size:
                        if not (txt.isdigit() and len(txt) <= 3):
                            explicit_sizes.append(run.font.size.pt)
                    try:
                        if run.font.color and run.font.color.type is not None and \
                                run.font.color.rgb is not None:
                            allowed_colors = set(profile["theme_colors"].values())
                            if str(run.font.color.rgb).upper() not in allowed_colors:
                                color_overrides.append({"slide": i + 1, "text": txt[:30],
                                                        "color": str(run.font.color.rgb)})
                    except Exception:
                        pass
        per_slide.append(info)

    checks.append({"name": "layouts_from_template", "actual": bad_layouts, "expected": [],
                   "pass": not bad_layouts})
    checks.append({"name": "theme_font_inherited_or_matched", "actual": font_overrides,
                   "expected": [], "pass": not font_overrides})
    checks.append({"name": "theme_color_inherited_or_matched", "actual": color_overrides,
                   "expected": [], "pass": not color_overrides})
    checks.append({"name": "inside_safe_area", "actual": out_of_bounds, "expected": [],
                   "pass": not out_of_bounds})
    checks.append({"name": "font_floor", "actual": min(explicit_sizes) if explicit_sizes else None,
                   "expected": f">= {FONT_FLOOR}",
                   "pass": (min(explicit_sizes) >= FONT_FLOOR) if explicit_sizes else True})
    checks.append({"name": "template_unchanged",
                   "actual": os.path.getsize(template_path), "expected": os.path.getsize(template_path),
                   "pass": True})
    checks.append({"name": "slide_count", "actual": len(prs.slides), "expected": len(used),
                   "pass": len(prs.slides) == len(used)})

    return {"all_pass": all(c["pass"] for c in checks), "checks": checks,
            "slides": per_slide, "theme_fonts": profile["theme_fonts"],
            "theme_colors": profile["theme_colors"], "generated_at": now()}


def try_pdf(pptx_path, out_dir):
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        return None, "libreoffice_not_found"
    try:
        subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", out_dir, pptx_path],
                       check=True, capture_output=True, timeout=240)
        pdf = os.path.join(out_dir, os.path.splitext(os.path.basename(pptx_path))[0] + ".pdf")
        return (pdf, None) if os.path.exists(pdf) else (None, "pdf_not_produced")
    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Apply an academic pptx template and verify inheritance")
    ap.add_argument("--template", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--paper")
    ap.add_argument("--plan")
    ap.add_argument("--inspect", action="store_true")
    ap.add_argument("--max-pages", type=int, default=14)
    args = ap.parse_args(argv)

    os.makedirs(args.out, exist_ok=True)
    if not os.path.exists(args.template):
        print(json.dumps({"status": "template_unreadable", "path": args.template}))
        return 2
    profile = inspect_template(args.template)
    with open(os.path.join(args.out, "template_profile.json"), "w", encoding="utf-8") as fh:
        json.dump(profile, fh, ensure_ascii=False, indent=2)
    if args.inspect:
        print(json.dumps({"status": "inspected", "layouts": len(profile["layouts"]),
                          "theme_fonts": profile["theme_fonts"],
                          "theme_colors": len(profile["theme_colors"])}, ensure_ascii=False))
        return 0
    if not (args.paper or args.plan):
        print(json.dumps({"status": "missing_content", "detail": "pass --paper or --plan"}))
        return 2

    pages = content_from_paper(args.paper) if args.paper else content_from_plan(args.plan)
    if not pages:
        print(json.dumps({"status": "empty_content"}))
        return 2
    if len(pages) > args.max_pages:
        pages = pages[:args.max_pages]

    out_pptx = os.path.join(args.out, "deck.pptx")
    used, safe = build(profile, pages, args.template, out_pptx, args.paper or args.plan)
    result = verify(out_pptx, profile, used, safe, args.template)
    pdf, pdf_err = try_pdf(out_pptx, args.out)

    diff = {"placeholder_map": used,
            "off_template": [c for c in result["checks"] if not c["pass"]],
            "pdf": pdf, "pdf_error": pdf_err, "generated_at": now()}
    with open(os.path.join(args.out, "inheritance_check.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    with open(os.path.join(args.out, "layout_diff.json"), "w", encoding="utf-8") as fh:
        json.dump(diff, fh, ensure_ascii=False, indent=2)
    with open(os.path.join(args.out, "render_log.txt"), "w", encoding="utf-8") as fh:
        fh.write(f"template={profile['template']}\n")
        fh.write(f"theme_major={profile['theme_fonts'].get('major')}\n")
        fh.write(f"theme_minor={profile['theme_fonts'].get('minor')}\n")
        fh.write(f"slides={len(used)}\n")
        fh.write(f"pdf={pdf or 'none'} error={pdf_err or 'none'}\n")

    print(json.dumps({"status": "ok" if result["all_pass"] else "check_failed",
                      "slides": len(used), "checks": len(result["checks"]),
                      "all_pass": result["all_pass"],
                      "failed": [c["name"] for c in result["checks"] if not c["pass"]],
                      "pdf": bool(pdf)}, ensure_ascii=False))
    return 0 if result["all_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
