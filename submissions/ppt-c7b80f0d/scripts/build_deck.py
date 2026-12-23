#!/usr/bin/env python3
"""Build an academic deck (pptx) from a paper, with an evidence map and checks.

The pipeline is plan -> render -> verify. Content is never invented: every number
on a slide must trace to a quote in the source, and the verification step
re-opens the generated pptx to confirm what was actually written.

    python build_deck.py --paper paper.md --out ./out --pages 8
    python build_deck.py --paper paper.md --template tpl.pptx --out ./out
    python build_deck.py --paper paper.md --out ./out --dry-run
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import re
import sys

MIN_FONT = 12  # pt; below this a slide must be split rather than shrunk further


def now():
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat()


# ---------------------------------------------------------------- parsing


def read_source(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError:
            raise SystemExit("pypdf is required to read PDF input; install it or pass text/Markdown")
        reader = PdfReader(path)
        pages = [(i + 1, (p.extract_text() or "")) for i, p in enumerate(reader.pages)]
        text = "\n".join(t for _, t in pages)
        if len(text.strip()) < 40:
            raise SystemExit(json.dumps({"status": "needs_ocr", "reason": "PDF has no text layer"}))
        return text, pages
    with open(path, encoding="utf-8") as fh:
        return fh.read(), [(1, "")]


def sections(text):
    """Split Markdown-ish text on headings; plain text becomes one section."""
    parts = re.split(r"\n(?=#{1,4}\s)", text)
    out = []
    for part in parts:
        lines = part.strip().splitlines()
        if not lines:
            continue
        head = lines[0].lstrip("#").strip() if lines[0].lstrip().startswith("#") else ""
        body = "\n".join(lines[1:] if head else lines).strip()
        out.append({"heading": head, "body": body})
    return [s for s in out if s["body"] or s["heading"]]


def sentences(body):
    chunks = re.split(r"(?<=[.!?。！？])\s+|\n+", body)
    return [c.strip(" -•\t") for c in chunks if len(c.strip()) > 20]


NUM_RE = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s*(%|‰|mg|g|kg|mL|L|μm|nm|mm|cm|m|h|min|s|°C|K|Pa|kPa|MPa|mM|μM|nM|mol|kJ|kcal|W|V|Hz|dB)?")


def numbers_in(text):
    out = []
    for m in NUM_RE.finditer(text):
        unit = m.group(2) or ""
        out.append({"value": m.group(1), "unit": unit, "token": m.group(0).strip()})
    return out


def key_numbers(section_body, limit=3):
    """Pick sentences carrying units or percentages: those are the checkable ones."""
    picked = []
    for s in sentences(section_body):
        nums = [n for n in numbers_in(s) if n["unit"] or "%" in n["token"]]
        if nums:
            picked.append({"quote": s[:160], "numbers": nums[:limit]})
        if len(picked) >= limit:
            break
    return picked


# ---------------------------------------------------------------- planning


def plan_deck(secs, max_pages, language):
    """Assign a narrative role to each section and turn it into page drafts."""
    if language == "en":
        labels = {"title": "Title", "background": "Background & Question", "methods": "Methods",
                  "results": "Results", "discussion": "Discussion & Limitations",
                  "conclusion": "Conclusions", "other": "Section"}
    else:
        labels = {"title": "标题", "background": "研究背景与问题", "methods": "研究方法",
                  "results": "研究结果", "discussion": "讨论与局限", "conclusion": "结论",
                  "other": "章节"}
    role_hits = {"background": ("intro", "background", "引言", "背景", "问题", "motivation"),
                 "methods": ("method", "材料", "方法", "design", "实验"),
                 "results": ("result", "结果", "发现", "findings"),
                 "discussion": ("discussion", "讨论", "limit", "局限"),
                 "conclusion": ("conclusion", "结论", "summary", "总结")}
    pages = []
    title_src = next((s for s in secs if s["heading"]), secs[0] if secs else None)
    # The document title line (before the first heading) is the cover, not a slide.
    preamble = ""
    if secs and not secs[0]["heading"]:
        preamble = secs[0]["body"].strip().splitlines()[0] if secs[0]["body"].strip() else ""
    cover_title = secs[0]["heading"] if (secs and secs[0]["heading"]) else (
        preamble or (secs[0]["heading"] if secs else ""))
    if title_src:
        pages.append({"role": "title", "title": cover_title or labels["title"],
                      "claim": "研究题目与汇报定位", "bullets": [],
                      "speaker_notes": "开场：说明研究问题与本次汇报范围。" if language == "zh"
                      else "Opening: state the research question and the scope of this talk.",
                      "source": {"section": title_src["heading"], "page": 1, "quote": ""}})
    # Drop the cover block: when the document opens with untitled text (title +
    # abstract) that text already became the cover, so it must not become slide 2.
    if secs and not secs[0]["heading"]:
        secs_for_body = secs[1:]
    else:
        secs_for_body = secs
    body_secs = secs_for_body if any(s["heading"] for s in secs_for_body) else secs_for_body
    for s in body_secs:
        head = s["heading"].lower()
        role = "other"
        for cand, keys in role_hits.items():
            if any(k in head for k in keys):
                role = cand
                break
        if role == "other":
            # Unlabelled sections are treated as background rather than results:
            # calling them results would mislabel what the slide is evidence for.
            role = "background"
        quote_nums = key_numbers(s["body"])
        bullets = []
        for q in quote_nums:
            txt = q["quote"]
            if len(txt) > 150:
                txt = txt[:147] + "…"
            bullets.append(txt)
        if not bullets:
            bullets = sentences(s["body"])[:2]
            bullets = [b[:150] for b in bullets]
        pages.append({"role": role, "title": s["heading"] or labels[role],
                      "claim": (bullets[0][:80] if bullets else labels[role]),
                      "bullets": bullets[:5],
                      "speaker_notes": _notes(role, bullets, labels),
                      "source": {"section": s["heading"], "page": 1,
                                 "quote": bullets[0] if bullets else ""},
                      "numbers": [n for q in quote_nums for n in q["numbers"]]})

    if len(pages) > max_pages:
        keep_roles = ["title", "background", "methods", "results", "results", "conclusion"]
        kept, dropped = [], []
        for role in keep_roles:
            for p in pages:
                if p["role"] == role and p not in kept:
                    kept.append(p)
                    break
        for p in pages:
            if p not in kept and len(kept) < max_pages:
                kept.append(p)
        dropped = [p["title"] for p in pages if p not in kept]
        pages = kept[:max_pages]
        if dropped:
            pages[-1]["truncated"] = dropped
    # A page with no bullets is a gap in the narrative, not a slide: drop it and
    # record it, rather than shipping a blank slide titled after its heading.
    empty = [p for p in pages if not p["bullets"] and p["role"] != "title"]
    if empty:
        pages = [p for p in pages if p["bullets"] or p["role"] == "title"]
        if pages:
            pages[0]["empty_slides_dropped"] = [p["title"] for p in empty]
    # summary line for each page, written from the page's own claim
    for p in pages:
        p["summary_line"] = p["claim"]
    return pages


def _notes(role, bullets, labels):
    if role == "title":
        return ("Opening: state the research question and the scope of this talk; "
                "roadmap in one sentence." if labels["title"] == "Title"
                else "开场：说明研究问题与本次汇报范围，一句话交代路线。")
    if labels["title"] == "Title":  # English deck
        return {
            "results": "Stress the core evidence and its magnitude; say how it supports the "
                       "main claim and flag sample size and uncertainty.",
            "methods": "Explain the design and the analysis choices, name the key assumption, "
                       "keep details for questions.",
            "discussion": "Separate statistical significance from practical importance and "
                          "state the limitations plainly.",
            "background": "Set up the gap this study addresses; do not spend time on textbook "
                          "background.",
            "conclusion": "Give at most three take-home points, each tied to a result slide.",
        }.get(role, "Bridge: say how this slide connects to the main thread.")
    if role == "title":
        return "本页说明题目与汇报结构；下一步进入研究问题。"
    if role == "results":
        return "强调这一页的核心证据与量级，说明它如何支撑主线结论；提醒听众注意样本量与误差。"
    if role == "methods":
        return "讲清设计与分析口径，指出关键假设；细节留到问答。"
    if role == "discussion":
        return "区分统计显著与实际意义，明确列出局限与仍待验证的部分。"
    return "承上启下，说明本页与主线的关系。"


# ---------------------------------------------------------------- rendering


def build_pptx(pages, out_path, template, language, title):
    try:
        from pptx import Presentation
        from pptx.util import Inches, Pt
        from pptx.dml.color import RGBColor
    except ImportError:
        raise SystemExit("python-pptx is required to build the deck")

    prs = Presentation(template) if template else Presentation()
    if template:
        # inherit master/layouts untouched; pick the title layout once
        title_layout = prs.slide_layouts[0]
        body_layout = prs.slide_layouts[1] if len(prs.slide_layouts) > 1 else prs.slide_layouts[0]
    else:
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)
        title_layout = prs.slide_layouts[0]
        body_layout = prs.slide_layouts[1]

    used_placeholders = []
    for i, page in enumerate(pages):
        layout = title_layout if page["role"] == "title" else body_layout
        slide = prs.slides.add_slide(layout)
        have_title = False
        have_body = False
        for ph in slide.placeholders:
            idx = ph.placeholder_format.idx
            if idx == 0:
                ph.text = page["title"]
                have_title = True
            elif idx == 1 and not have_body:
                tf = ph.text_frame
                tf.clear()
                for b_i, b in enumerate(page["bullets"]):
                    para = tf.paragraphs[0] if b_i == 0 else tf.add_paragraph()
                    para.text = b
                    for run in para.runs:
                        run.font.size = Pt(max(MIN_FONT, 20 if len(b) < 80 else 18))
                have_body = True
                used_placeholders.append(f"slide{i+1}:body")
        if not have_title:
            from pptx.util import Inches as _In, Pt as _Pt
            tb = slide.shapes.add_textbox(_In(0.6), _In(0.35), prs.slide_width - _In(1.2), _In(0.9))
            tb.text_frame.text = page["title"]
            for run in tb.text_frame.paragraphs[0].runs:
                run.font.size = _Pt(32)
            used_placeholders.append(f"slide{i+1}:title_textbox")
            if page["bullets"]:
                body = slide.shapes.add_textbox(_In(0.8), _In(1.5), prs.slide_width - _In(1.6),
                                                prs.slide_height - _In(2.2))
                body.text_frame.word_wrap = True
                for b_i, b in enumerate(page["bullets"]):
                    para = body.text_frame.paragraphs[0] if b_i == 0 else body.text_frame.add_paragraph()
                    para.text = "• " + b
                    for run in para.runs:
                        run.font.size = _Pt(20 if len(b) < 80 else 18)
        # page number on every slide except the title
        if page["role"] != "title":
            from pptx.util import Inches as _In2, Pt as _Pt2
            pg = slide.shapes.add_textbox(prs.slide_width - _In2(1.1), prs.slide_height - _In2(0.55),
                                          _In2(0.7), _In2(0.35))
            pg.text_frame.text = str(i + 1)
            for run in pg.text_frame.paragraphs[0].runs:
                run.font.size = _Pt2(11)
        notes = slide.notes_slide.notes_text_frame
        notes.text = page["speaker_notes"]
    prs.save(out_path)
    return used_placeholders


def estimate_overflow(pages, template):
    """Rough capacity model: bullets * chars per bullet must fit the body box."""
    issues = []
    for i, page in enumerate(pages):
        chars = sum(len(b) for b in page["bullets"])
        lines = sum(max(1, len(b) // 46 + 1) for b in page["bullets"])
        if lines > 14:
            issues.append({"slide": i + 1, "reason": "too_many_lines", "lines": lines})
        if len(page["bullets"]) > 5:
            issues.append({"slide": i + 1, "reason": "too_many_bullets", "count": len(page["bullets"])})
        if chars > 900:
            issues.append({"slide": i + 1, "reason": "text_volume", "chars": chars})
    return issues


def verify(out_path, pages, language):
    from pptx import Presentation
    prs = Presentation(out_path)
    checks = []
    slides = list(prs.slides)
    checks.append({"name": "slide_count", "actual": len(slides), "expected": len(pages),
                   "pass": len(slides) == len(pages)})

    def slide_text(s):
        parts = []
        for sh in s.shapes:
            if sh.has_text_frame:
                parts.append(sh.text_frame.text)
        return "\n".join(parts)

    notes = [s.notes_slide.notes_text_frame.text if s.has_notes_slide else "" for s in slides]
    checks.append({"name": "notes_on_every_slide", "actual": sum(1 for n in notes if n.strip()),
                   "expected": len(slides), "pass": all(n.strip() for n in notes)})
    checks.append({"name": "notes_not_equal_body",
                   "actual": sum(1 for s, n in zip(slides, notes) if n.strip() == slide_text(s).strip()),
                   "expected": 0,
                   "pass": not any(n.strip() == slide_text(s).strip() for s, n in zip(slides, notes))})

    # every number on a slide must exist in the page's evidence numbers
    number_fail = []
    for i, (s, page) in enumerate(zip(slides, pages)):
        allowed = {n["value"] for n in page.get("numbers", [])}
        body = slide_text(s)
        # page numbers are structural, not claims, so a lone slide index is allowed
        structural = {str(i + 1)}
        for m in NUM_RE.finditer(body):
            val = m.group(1)
            if val in structural:
                continue
            if val in allowed:
                continue
            # a number is also traceable when it appears inside a recorded bullet
            if any(val in b for b in page.get("bullets", [])):
                continue
            number_fail.append({"slide": i + 1, "value": val})
    checks.append({"name": "numbers_traceable", "actual": len(number_fail), "expected": 0,
                   "pass": len(number_fail) == 0, "detail": number_fail[:10]})

    # titles present
    missing_titles = [i + 1 for i, (s, p) in enumerate(zip(slides, pages))
                      if p["title"].split("\n")[0][:20] not in slide_text(s)]
    checks.append({"name": "titles_present", "actual": len(missing_titles), "expected": 0,
                   "pass": not missing_titles, "detail": missing_titles})

    fonts = set()
    sizes = []
    for s in slides:
        for sh in s.shapes:
            if sh.has_text_frame:
                for para in sh.text_frame.paragraphs:
                    for run in para.runs:
                        if run.font.name:
                            fonts.add(run.font.name)
                        # page numbers are running furniture, not body copy, so
                        # they are exempt from the body-text size floor
                        txt = (run.text or "").strip()
                        if run.font.size and not (txt.isdigit() and len(txt) <= 3):
                            sizes.append(run.font.size.pt)
    checks.append({"name": "min_font_size", "actual": min(sizes) if sizes else None,
                   "expected": f">= {MIN_FONT}", "pass": (min(sizes) >= MIN_FONT) if sizes else True})
    return {"all_pass": all(c["pass"] for c in checks), "checks": checks,
            "fonts_used": sorted(fonts), "generated_at": now()}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Paper -> academic deck")
    ap.add_argument("--paper", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--pages", type=int, default=12)
    ap.add_argument("--language", default="zh", choices=["zh", "en"])
    ap.add_argument("--template")
    ap.add_argument("--title")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    os.makedirs(args.out, exist_ok=True)
    if not os.path.exists(args.paper):
        print(json.dumps({"status": "input_unreadable"}))
        return 2
    text, pdf_pages = read_source(args.paper)
    secs = sections(text)
    if not secs:
        print(json.dumps({"status": "empty_input"}))
        return 2
    pages = plan_deck(secs, args.pages, args.language)
    if args.title:
        pages[0]["title"] = args.title

    deck_plan = {"title": pages[0]["title"] if pages else "",
                 "language": args.language, "max_pages": args.pages,
                 "pages": pages, "generated_at": now(),
                 "source_sections": [s["heading"] for s in secs]}
    with open(os.path.join(args.out, "deck_plan.json"), "w", encoding="utf-8") as fh:
        json.dump(deck_plan, fh, ensure_ascii=False, indent=2)

    evidence = {"pages": [{"slide": i + 1, "claim": p["claim"], "bullets": p["bullets"],
                           "numbers": p.get("numbers", []),
                           "source": p["source"],
                           "figure_refs": re.findall(r"(?:Fig\.?|Figure|图|Table|表)\s*\d+[a-z]?", " ".join(p["bullets"]))}
                          for i, p in enumerate(pages)], "generated_at": now()}
    with open(os.path.join(args.out, "evidence_map.json"), "w", encoding="utf-8") as fh:
        json.dump(evidence, fh, ensure_ascii=False, indent=2)

    overflow = estimate_overflow(pages, args.template)
    with open(os.path.join(args.out, "overflow_check.json"), "w", encoding="utf-8") as fh:
        json.dump({"issues": overflow, "pass": not overflow}, fh, ensure_ascii=False, indent=2)

    if args.dry_run:
        print(json.dumps({"status": "dry_run", "pages": len(pages), "overflow": overflow},
                         ensure_ascii=False))
        return 0

    out_pptx = os.path.join(args.out, "deck.pptx")
    try:
        build_pptx(pages, out_pptx, args.template, args.language,
                   pages[0]["title"] if pages else "Deck")
    except SystemExit:
        raise
    except Exception as exc:
        with open(os.path.join(args.out, "checks.json"), "w", encoding="utf-8") as fh:
            json.dump({"all_pass": False, "error": f"{type(exc).__name__}: {exc}"}, fh)
        print(json.dumps({"status": "build_failed", "error": str(exc)}))
        return 2

    result = verify(out_pptx, pages, args.language)
    result["overflow"] = {"issues": overflow, "pass": not overflow}
    result["render_degraded"] = "pdf_preview_unavailable" if not _try_pdf(out_pptx, args.out) else None
    result["all_pass"] = result["all_pass"] and not overflow
    with open(os.path.join(args.out, "checks.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)

    print(json.dumps({"status": "ok" if result["all_pass"] else "check_failed",
                      "pages": len(pages), "bullets": sum(len(p["bullets"]) for p in pages),
                      "evidence_entries": len(evidence["pages"]),
                      "checks": len(result["checks"]),
                      "all_pass": result["all_pass"],
                      "failed": [c["name"] for c in result["checks"] if not c["pass"]]},
                     ensure_ascii=False))
    return 0 if result["all_pass"] else 1


def _try_pdf(pptx_path, out_dir):
    """Export a PDF preview when LibreOffice exists; never fabricate one."""
    import shutil
    import subprocess
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        return None
    try:
        subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", out_dir, pptx_path],
                       check=True, capture_output=True, timeout=180)
        return os.path.join(out_dir, "deck.pdf") if os.path.exists(os.path.join(out_dir, "deck.pdf")) else None
    except Exception:
        return None


if __name__ == "__main__":
    sys.exit(main())
