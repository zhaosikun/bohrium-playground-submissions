#!/usr/bin/env python3
"""Versioned editing of a structured academic deck, with per-page diffs.

Edits never modify a version in place: each run writes a new versions/vN directory
and moves the HEAD pointer, so any earlier revision stays readable, comparable and
replayable. `--revert` creates a new version equal to an old one instead of
deleting history.

    python edit_deck.py --deck deck.json --out ./out --op compress --targets 3,4 --to-bullets 3
    python edit_deck.py --deck deck.json --out ./out --op retarget --audience reviewer
    python edit_deck.py --deck deck.json --out ./out --revert v1
"""
from __future__ import annotations

import argparse
import copy
import datetime as _dt
import json
import os
import re
import sys

PROTECTED_PATTERNS = [
    (re.compile(r"\bn\s*=\s*\d+", re.I), "sample size"),
    (re.compile(r"\d+(\.\d+)?\s*%"), "percentage"),
    (re.compile(r"\b(95%|CI|SD|SE)\b", re.I), "uncertainty descriptor"),
    (re.compile(r"\bp\s*[<=]\s*0?\.\d+", re.I), "p value"),
    (re.compile(r"\b(adjusted|校正|湿重|干重|total|free)\b", re.I), "qualifier"),
    (re.compile(r"\b(mg|g|kg|mL|L|μmol|mM|°C|h|min|s)\b"), "unit"),
]


def now():
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat()


def load_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def dump_json(path, obj):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2)


def version_dirs(out):
    root = os.path.join(out, "versions")
    if not os.path.isdir(root):
        return []
    return sorted([d for d in os.listdir(root) if re.fullmatch(r"v\d+", d)],
                  key=lambda s: int(s[1:]))


def read_head(out):
    p = os.path.join(out, "HEAD")
    if os.path.exists(p):
        return open(p, encoding="utf-8").read().strip()
    vs = version_dirs(out)
    return vs[-1] if vs else None


def write_head(out, version):
    with open(os.path.join(out, "HEAD"), "w", encoding="utf-8") as fh:
        fh.write(version + "\n")


def load_version(out, version):
    path = os.path.join(out, "versions", version, "deck.json")
    if not os.path.exists(path):
        return None
    return load_json(path)


def protected_tokens(text):
    found = []
    for pat, label in PROTECTED_PATTERNS:
        for m in pat.finditer(text):
            found.append((label, m.group(0)))
    return found


def page_numbers(page):
    vals = set()
    for b in page.get("bullets", []):
        for m in re.finditer(r"(?<![\w.])(\d+(?:\.\d+)?)", b):
            vals.add(m.group(1))
    return vals


# ---------------------------------------------------------------- operations


def op_compress(page, to_bullets, to_chars):
    """Keep the most information-dense bullets, in the original order.

    Bullets are ranked by how many protected tokens (units, sample sizes, effect
    sizes) they carry, then by brevity, so compression keeps the checkable facts
    rather than whichever sentences happened to come first.
    """
    original = list(page.get("bullets", []))
    if len(original) <= to_bullets:
        keep = original
    else:
        ranked = sorted(range(len(original)),
                        key=lambda i: (-len(protected_tokens(original[i])), len(original[i]), i))
        chosen = sorted(ranked[:to_bullets])
        keep = [original[i] for i in chosen]
    if to_chars:
        keep = [b if len(b) <= to_chars else b[:to_chars - 1] + "…" for b in keep]
    return keep


def op_expand(page, to_bullets, source_lines):
    """Grow a page using only sentences found in the source material."""
    bullets = list(page.get("bullets", []))
    for line in source_lines:
        if len(bullets) >= to_bullets:
            break
        if line and line not in bullets:
            bullets.append(line)
    return bullets


AUDIENCE_HINTS = {
    "advisor": "保留方法与口径细节，强调进度与下一步。",
    "reviewer": "先给结论与证据强度，明确局限与审稿人可能追问的点。",
    "peer": "可直接使用专业术语，突出方法与发现的差异点。",
    "public": "每条术语后补一句白话解释，减少统计细节。",
}


def op_retarget(page, audience):
    """Change emphasis, not facts.

    The audience hint belongs in the speaker notes (how to tell this page to that
    audience), never in the bullets — putting it on the slide would present
    delivery advice as if it were a research finding.
    """
    bullets = list(page.get("bullets", []))
    hint = AUDIENCE_HINTS.get(audience, "")
    return bullets, hint


def op_translate(page, language, dictionary):
    def tr(text):
        for src, dst in (dictionary or {}).items():
            if src in text:
                text = text.replace(src, dst)
        return text

    bullets = [tr(b) for b in page.get("bullets", [])]
    return bullets, None


def op_replace_figure(page, figure):
    """Replace a figure AND keep number, caption and in-text reference in sync."""
    figs = list(page.get("figures", []))
    old = figs[0]["ref"] if figs else None
    new_fig = {"ref": figure["ref"], "source": figure.get("source", ""),
               "caption": figure.get("caption", ""), "ratio": figure.get("ratio")}
    if old:
        figs = [new_fig if f.get("ref") == old else f for f in figs] or [new_fig]
    else:
        figs = [new_fig]
    bullets = list(page.get("bullets", []))
    if old:
        bullets = [b.replace(old, figure["ref"]) for b in bullets]
    return figs, bullets, old


def page_diff(old_page, new_page):
    fields = []
    detail = {}
    for f in ("title", "bullets", "notes", "figures"):
        if old_page.get(f) != new_page.get(f):
            fields.append(f)
    ob, nb = old_page.get("bullets", []), new_page.get("bullets", [])
    if ob != nb:
        detail["bullets"] = {"removed": [b for b in ob if b not in nb],
                             "added": [b for b in nb if b not in ob],
                             "kept": sum(1 for b in nb if b in ob)}
    on, nn = page_numbers(old_page), page_numbers(new_page)
    if on != nn:
        detail["numeric_delta"] = {"removed": sorted(on - nn), "added": sorted(nn - on)}
    return {"changed": bool(fields), "fields": fields, "detail": detail}


# ---------------------------------------------------------------- render


def render_pptx(deck, path):
    try:
        from pptx import Presentation
        from pptx.util import Inches, Pt
    except ImportError:
        return "python_pptx_missing"
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    for page in deck["pages"]:
        layout = prs.slide_layouts[0] if page.get("role") == "title" else prs.slide_layouts[1]
        slide = prs.slides.add_slide(layout)
        for ph in slide.placeholders:
            if ph.placeholder_format.idx == 0:
                ph.text = page.get("title", "")
            elif ph.placeholder_format.idx == 1:
                tf = ph.text_frame
                tf.clear()
                for i, b in enumerate(page.get("bullets", [])):
                    para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
                    para.text = b
                    for run in para.runs:
                        run.font.size = Pt(20 if len(b) < 80 else 18)
        if page.get("notes"):
            slide.notes_slide.notes_text_frame.text = page["notes"]
    prs.save(path)
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(description="Versioned academic deck editing")
    ap.add_argument("--deck", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--op", choices=["compress", "expand", "retarget", "translate", "replace_figure"])
    ap.add_argument("--targets", help="comma separated page ids or 1-based indices")
    ap.add_argument("--to-bullets", type=int)
    ap.add_argument("--to-chars", type=int)
    ap.add_argument("--audience", choices=sorted(AUDIENCE_HINTS))
    ap.add_argument("--language")
    ap.add_argument("--dictionary", help="JSON map for translate")
    ap.add_argument("--figure", help="JSON string or path for replace_figure")
    ap.add_argument("--source", help="text file used by expand")
    ap.add_argument("--reason", default="")
    ap.add_argument("--revert")
    ap.add_argument("--init", action="store_true", help="store the given deck as v1")
    args = ap.parse_args(argv)

    os.makedirs(os.path.join(args.out, "versions"), exist_ok=True)
    edit_log = os.path.join(args.out, "edit_log.jsonl")

    # ---- initialise or load the working deck --------------------------
    if args.init or not version_dirs(args.out):
        deck = load_json(args.deck)
        base = "v1"
        vdir = os.path.join(args.out, "versions", "v1")
        os.makedirs(vdir, exist_ok=True)
        dump_json(os.path.join(vdir, "deck.json"), deck)
        dump_json(os.path.join(vdir, "diff.json"), {"parent": None, "pages": [],
                                                    "unchanged_pages": [p["id"] for p in deck["pages"]]})
        with open(os.path.join(vdir, "notes.md"), "w", encoding="utf-8") as fh:
            fh.write("# v1\n\n初始版本（未编辑）。\n")
        write_head(args.out, "v1")
        render_pptx(deck, os.path.join(vdir, "deck.pptx"))
        with open(edit_log, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"at": now(), "action": "init", "version": "v1",
                                 "pages": len(deck["pages"])}, ensure_ascii=False) + "\n")
        if args.init or not args.op and not args.revert:
            print(json.dumps({"status": "initialised", "version": "v1",
                              "pages": len(deck["pages"])}, ensure_ascii=False))
            return 0
    head = read_head(args.out)
    base_deck = load_version(args.out, head)
    if base_deck is None:
        print(json.dumps({"status": "base_version_missing", "head": head}))
        return 2

    vs = version_dirs(args.out)
    next_n = (int(vs[-1][1:]) + 1) if vs else 1
    new_version = f"v{next_n}"
    vdir = os.path.join(args.out, "versions", new_version)
    # The directory is created only once the edit is known to succeed: a refused
    # edit must not leave an empty version behind, or the version chain would
    # show revisions that never existed.

    # ---- revert: new version, same content as an old one --------------
    if args.revert:
        target = load_version(args.out, args.revert)
        if target is None:
            print(json.dumps({"status": "version_not_found", "wanted": args.revert}))
            return 2
        os.makedirs(vdir, exist_ok=True)
        dump_json(os.path.join(vdir, "deck.json"), target)
        dump_json(os.path.join(vdir, "diff.json"),
                  {"parent": head, "reverted_from": args.revert, "pages": [],
                   "unchanged_pages": [p["id"] for p in target["pages"]]})
        with open(os.path.join(vdir, "notes.md"), "w", encoding="utf-8") as fh:
            fh.write(f"# {new_version}\n\n回退到 {args.revert} 的内容；历史版本保留未删除。\n")
        render_pptx(target, os.path.join(vdir, "deck.pptx"))
        write_head(args.out, new_version)
        with open(edit_log, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"at": now(), "action": "revert", "base_version": head,
                                 "version": new_version, "reverted_from": args.revert},
                                ensure_ascii=False) + "\n")
        print(json.dumps({"status": "reverted", "version": new_version,
                          "content_of": args.revert}, ensure_ascii=False))
        return 0

    if not args.op:
        print(json.dumps({"status": "no_operation"}))
        return 2

    deck = copy.deepcopy(base_deck)
    pages = deck["pages"]
    targets = []
    if args.targets:
        for t in args.targets.split(","):
            t = t.strip()
            hit = next((p for p in pages if str(p.get("id")) == t), None)
            if hit is None and t.isdigit() and 1 <= int(t) <= len(pages):
                hit = pages[int(t) - 1]
            if hit is None:
                print(json.dumps({"status": "target_not_found", "target": t}))
                return 2
            targets.append(hit)
    else:
        targets = pages

    dictionary = load_json(args.dictionary) if args.dictionary and os.path.exists(args.dictionary) else {}
    figure = None
    if args.figure:
        figure = load_json(args.figure) if os.path.exists(args.figure) else json.loads(args.figure)
    source_lines = []
    if args.source and os.path.exists(args.source):
        source_lines = [l.strip() for l in open(args.source, encoding="utf-8")
                        if len(l.strip()) > 30]

    diffs, failures = [], []
    for page in targets:
        before = copy.deepcopy(page)
        reason = args.reason
        if args.op == "compress":
            new_bullets = op_compress(page, args.to_bullets or 3, args.to_chars)
            lost = [t for b in before.get("bullets", []) for t in protected_tokens(b)
                    if not any(t[1] in nb for nb in new_bullets)]
            if lost:
                failures.append({"page": page["id"], "code": "protected_info_would_be_lost",
                                 "lost": lost[:5]})
                continue
            page["bullets"] = new_bullets
            reason = reason or f"compress: {len(before.get('bullets', []))} -> {len(new_bullets)} bullets"
        elif args.op == "expand":
            page["bullets"] = op_expand(page, args.to_bullets or 5, source_lines)
            reason = reason or f"expand to {len(page['bullets'])} bullets from source"
        elif args.op == "retarget":
            page["bullets"], hint = op_retarget(page, args.audience or "advisor")
            if hint:
                page["notes"] = (page.get("notes", "").rstrip() + f" 面向{args.audience}：{hint}").strip()
            page["audience"] = args.audience
            reason = reason or f"retarget audience={args.audience}: {hint}"
        elif args.op == "translate":
            page["bullets"], _ = op_translate(page, args.language, dictionary)
            page["language"] = args.language
            reason = reason or f"translate to {args.language} via provided dictionary"
        elif args.op == "replace_figure":
            if not figure:
                failures.append({"page": page["id"], "code": "figure_spec_missing"})
                continue
            figs, bullets, old_ref = op_replace_figure(page, figure)
            page["figures"] = figs
            page["bullets"] = bullets
            # old_ref already carries the "图"/"Fig." prefix, so do not repeat it
            page["notes"] = (page.get("notes", "").rstrip()
                             + f" {old_ref} 已替换为 {figure['ref']}（图注与正文引用同步更新）。").strip()
            reason = reason or f"replace figure {old_ref} -> {figure['ref']} (ref, caption, in-text synced)"
        d = page_diff(before, page)
        d.update({"page": page.get("id"), "reason": reason})
        diffs.append(d)

    if failures:
        print(json.dumps({"status": "refused", "failures": failures}, ensure_ascii=False))
        return 1

    changed_ids = {d["page"] for d in diffs if d["changed"]}
    unchanged = [p["id"] for p in pages if p["id"] not in changed_ids]
    # page count and order must not drift
    if [p["id"] for p in pages] != [p["id"] for p in base_deck["pages"]]:
        print(json.dumps({"status": "page_structure_changed"}))
        return 1

    os.makedirs(vdir, exist_ok=True)
    dump_json(os.path.join(vdir, "deck.json"), deck)
    dump_json(os.path.join(vdir, "diff.json"), {"parent": head, "pages": diffs,
                                                "unchanged_pages": unchanged,
                                                "generated_at": now()})
    with open(os.path.join(vdir, "notes.md"), "w", encoding="utf-8") as fh:
        fh.write(f"# {new_version}\n\n基于 {head}；操作 `{args.op}`。\n\n")
        for d in diffs:
            if not d["changed"]:
                continue
            fh.write(f"## 第 {d['page']} 页\n\n- 理由：{d['reason']}\n")
            det = d.get("detail", {})
            if "bullets" in det:
                for r in det["bullets"]["removed"]:
                    fh.write(f"- 删除：{r}\n")
                for a in det["bullets"]["added"]:
                    fh.write(f"- 新增：{a}\n")
            if "numeric_delta" in det:
                fh.write(f"- 数字变化：{det['numeric_delta']}\n")
    render_err = render_pptx(deck, os.path.join(vdir, "deck.pptx"))
    write_head(args.out, new_version)
    with open(edit_log, "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"at": now(), "action": args.op, "base_version": head,
                             "version": new_version, "changed": sorted(changed_ids),
                             "reason": args.reason or args.op}, ensure_ascii=False) + "\n")

    print(json.dumps({"status": "ok", "version": new_version, "base": head,
                      "changed_pages": sorted(changed_ids), "unchanged_pages": len(unchanged),
                      "render": render_err or "ok"}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
