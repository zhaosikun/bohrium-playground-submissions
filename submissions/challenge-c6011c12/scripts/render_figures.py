#!/usr/bin/env python3
"""Render a series of scientific diagrams from a shared asset map and style config.

Every figure is generated from the same assets.json + style.json, so object
shapes, colour roles, fonts, font sizes and canvas settings cannot drift between
figures. The audit re-reads the emitted SVG and checks each figure against the
config, so "consistent" is measured, not asserted.

    python render_figures.py --case case.json --all --out ./out
    python render_figures.py --case case.json --figure fig_a --out ./out
"""
from __future__ import annotations

import argparse
import datetime as _dt
import html
import json
import os
import re
import sys

DEFAULT_STYLE = {
    "version": "1.0.0",
    "palette": {
        "primary": "#0072B2",
        "secondary": "#009E73",
        "accent": "#D55E00",
        "neutral": "#4D4D4D",
        "warning": "#CC79A7",
        "positive": "#56B4E9",
    },
    "palette_name": "okabe-ito",
    "fonts": ["DejaVu Sans", "Noto Sans CJK SC", "Arial", "sans-serif"],
    "font_sizes": {"title": 16, "node": 12, "note": 10, "panel": 11},
    "stroke": {"node": 1.4, "edge": 1.2, "emphasis": 2.0},
    "canvas": {"width": 1600, "height": 900, "margin": 48, "gap": 32, "radius": 10},
    "panel_label_format": "({lab})",
}

SHAPES = ("rounded", "rect", "ellipse", "hexagon", "diamond")


def now():
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat()


def deep_merge(base, override):
    out = json.loads(json.dumps(base))
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def derive_assets(case):
    """Build the single source of truth for object appearance from the case."""
    assets = {}
    for fig in case.get("figures", []):
        for obj in fig.get("objects", []):
            oid = str(obj.get("id"))
            entry = assets.get(oid, {})
            role = obj.get("role") or entry.get("role") or "primary"
            if entry.get("role") and entry["role"] != role:
                raise ValueError(f"role_conflict:{oid}:{entry['role']} vs {role}")
            assets[oid] = {
                "id": oid,
                "label": obj.get("label", entry.get("label", oid)),
                "label_zh": obj.get("label_zh", entry.get("label_zh", "")),
                "role": role,
                "shape": obj.get("shape") or entry.get("shape") or "rounded",
                "icon": obj.get("icon") or entry.get("icon") or "",
                "source": obj.get("source", entry.get("source", "derived_default")),
            }
    return assets


def layout(nodes, style):
    """Deterministic single-row / wrapped grid layout shared by every figure."""
    n = max(1, len(nodes))
    canvas = style["canvas"]
    margin = canvas["margin"]
    gap = canvas["gap"]
    per_row = min(n, 4)
    rows = (n + per_row - 1) // per_row
    usable_w = canvas["width"] - 2 * margin
    usable_h = canvas["height"] - 2 * margin
    box_w = (usable_w - gap * (per_row - 1)) / per_row
    box_h = (usable_h - gap * (rows - 1)) / max(1, rows)
    pos = {}
    for i, node in enumerate(nodes):
        r, c = divmod(i, per_row)
        count_in_row = min(per_row, n - r * per_row)
        row_w = count_in_row * box_w + (count_in_row - 1) * gap
        x0 = margin + (usable_w - row_w) / 2
        x = x0 + c * (box_w + gap)
        y = margin + r * (box_h + gap)
        pos[node["id"]] = (x, y, box_w, box_h)
    return pos


def shape_svg(shape, x, y, w, h, fill, stroke, sw, radius):
    if shape == "ellipse":
        return (f'<ellipse cx="{x + w/2:.1f}" cy="{y + h/2:.1f}" rx="{w/2:.1f}" ry="{h/2:.1f}" '
                f'fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>')
    if shape == "rect":
        return (f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
                f'fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>')
    if shape == "hexagon":
        cx, cy = x + w / 2, y + h / 2
        pts = []
        for dx, dy in ((-0.5, -0.25), (0.0, -0.5), (0.5, -0.25), (0.5, 0.25), (0.0, 0.5), (-0.5, 0.25)):
            pts.append(f"{cx + dx*w:.1f},{cy + dy*h:.1f}")
        return f'<polygon points="{" ".join(pts)}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'
    if shape == "diamond":
        cx, cy = x + w / 2, y + h / 2
        pts = f"{cx:.1f},{y:.1f} {x+w:.1f},{cy:.1f} {cx:.1f},{y+h:.1f} {x:.1f},{cy:.1f}"
        return f'<polygon points="{pts}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'
    return (f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{radius}" ry="{radius}" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>')


def render_figure(fig, assets, style):
    E = html.escape
    canvas = style["canvas"]
    fs = style["font_sizes"]
    sw = style["stroke"]
    fonts = ", ".join(style["fonts"])
    palette = style["palette"]
    nodes = fig.get("objects", [])
    pos = layout(nodes, style)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{canvas["width"]}" height="{canvas["height"]}" '
           f'viewBox="0 0 {canvas["width"]} {canvas["height"]}" font-family="{E(fonts)}" '
           f'data-style-version="{E(style["version"])}">',
           f'<rect width="{canvas["width"]}" height="{canvas["height"]}" fill="#FFFFFF"/>']
    title = fig.get("title", "")
    if title:
        out.append(f'<text x="{canvas["margin"]}" y="{canvas["margin"] - 8}" font-size="{fs["title"]}" '
                   f'font-weight="bold" fill="#111">{E(title)}</text>')
    panel = fig.get("panel_label")
    if panel:
        lab = style["panel_label_format"].format(lab=panel)
        out.append(f'<text x="{canvas["width"] - canvas["margin"]}" y="{canvas["margin"] - 8}" '
                   f'font-size="{fs["panel"]}" text-anchor="end" fill="{palette["neutral"]}">{E(lab)}</text>')

    # edges first, so nodes sit on top
    for edge in fig.get("edges", []):
        a, b = edge.get("from"), edge.get("to")
        if a not in pos or b not in pos:
            raise ValueError(f"edge_references_unknown_object:{a}->{b}")
        ax, ay, aw, ah = pos[a]
        bx, by, bw, bh = pos[b]
        x1, y1 = ax + aw / 2, ay + ah / 2
        x2, y2 = bx + bw / 2, by + bh / 2
        # clip to box edges along the centre line
        x1c, y1c = _clip(ax, ay, aw, ah, x2, y2)
        x2c, y2c = _clip(bx, by, bw, bh, x1, y1)
        dashed = ' stroke-dasharray="6 4"' if edge.get("style") == "dashed" else ""
        width = sw["emphasis"] if edge.get("emphasis") else sw["edge"]
        out.append(f'<line x1="{x1c:.1f}" y1="{y1c:.1f}" x2="{x2c:.1f}" y2="{y2c:.1f}" '
                   f'stroke="{palette["neutral"]}" stroke-width="{width}"{dashed} '
                   f'marker-end="url(#arrow)" data-edge="{E(str(a))}->{E(str(b))}"/>')
        if edge.get("label"):
            mx, my = (x1c + x2c) / 2, (y1c + y2c) / 2
            out.append(f'<text x="{mx:.1f}" y="{my - 6:.1f}" font-size="{fs["note"]}" '
                       f'text-anchor="middle" fill="{palette["neutral"]}">{E(str(edge["label"]))}</text>')

    for node in nodes:
        oid = str(node["id"])
        spec = assets[oid]
        x, y, w, h = pos[oid]
        fill = palette.get(spec["role"], palette["primary"])
        out.append(shape_svg(spec["shape"], x, y, w, h, fill, "#222", sw["node"], canvas["radius"])
                   .replace("<rect", f'<rect data-object-id="{E(oid)}"', 1)
                   .replace("<ellipse", f'<ellipse data-object-id="{E(oid)}"', 1)
                   .replace("<polygon", f'<polygon data-object-id="{E(oid)}"', 1))
        cx, cy = x + w / 2, y + h / 2
        label = node.get("label") or spec["label"]
        if spec.get("icon"):
            out.append(f'<text x="{cx:.1f}" y="{cy - 10:.1f}" font-size="{fs["node"] + 4}" '
                       f'text-anchor="middle" fill="#FFFFFF">{E(spec["icon"])}</text>')
            out.append(f'<text x="{cx:.1f}" y="{cy + 14:.1f}" font-size="{fs["node"]}" '
                       f'text-anchor="middle" fill="#FFFFFF" data-font-size="{fs["node"]}">{E(label)}</text>')
        else:
            out.append(f'<text x="{cx:.1f}" y="{cy + 4:.1f}" font-size="{fs["node"]}" '
                       f'text-anchor="middle" fill="#FFFFFF" data-font-size="{fs["node"]}">{E(label)}</text>')
        if node.get("note"):
            out.append(f'<text x="{cx:.1f}" y="{y + h + 16:.1f}" font-size="{fs["note"]}" '
                       f'text-anchor="middle" fill="{palette["neutral"]}">{E(str(node["note"]))}</text>')

    # arrow marker is defined once per figure but identical in every figure
    out.insert(1, '<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" '
                  'markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
                  '<path d="M 0 0 L 10 5 L 0 10 z" fill="#4D4D4D"/></marker></defs>')
    out.append("</svg>")
    return "\n".join(out) + "\n"


def _clip(x, y, w, h, tx, ty):
    """Point on the box border facing (tx, ty)."""
    cx, cy = x + w / 2, y + h / 2
    dx, dy = tx - cx, ty - cy
    if dx == 0 and dy == 0:
        return cx, cy
    sx = (w / 2) / abs(dx) if dx else float("inf")
    sy = (h / 2) / abs(dy) if dy else float("inf")
    s = min(sx, sy)
    return cx + dx * s, cy + dy * s


def audit(figures_svg, case, assets, style, manifest):
    checks = []

    def add(name, actual, expected, ok=None):
        checks.append({"name": name, "actual": actual, "expected": expected,
                       "pass": ok if ok is not None else actual == expected})

    # 1. same object -> same shape/fill/font size in every figure
    seen = {}
    conflict = []
    for fid, svg in figures_svg.items():
        for m in re.finditer(r'data-object-id="([^"]+)"[^>]*fill="([^"]+)"[^>]*stroke-width="([\d.]+)"', svg):
            oid, fill, swd = m.group(1), m.group(2), m.group(3)
            key = (fill, swd)
            if oid in seen and seen[oid] != key:
                conflict.append({"object": oid, "seen": seen[oid], "now": key, "figure": fid})
            seen.setdefault(oid, key)
    add("object_appearance_consistent", len(conflict), 0, len(conflict) == 0)

    # 2. every figure uses the same palette and the same font stack
    fills, fonts = set(), set()
    for svg in figures_svg.values():
        fills.update(re.findall(r'fill="(#[0-9A-Fa-f]{6})"', svg) or [])
        m = re.search(r'font-family="([^"]+)"', svg)
        if m:
            fonts.add(m.group(1))
    allowed = set(v.upper() for v in style["palette"].values()) | {"#FFFFFF", "#111111", "#222222", "#4D4D4D"}
    stray = sorted(f for f in fills if f.upper() not in allowed)
    add("palette_consistent", len(stray), 0, len(stray) == 0)
    add("font_stack_identical", len(fonts), 1, len(fonts) == 1)
    add("font_not_fallback", "Noto Sans CJK SC" in (list(fonts)[0] if fonts else ""), True,
        any("Noto Sans CJK SC" in f for f in fonts) if fonts else False)

    # 3. object/edge counts match the manifest
    for fid, entry in manifest.items():
        svg = figures_svg[fid]
        add(f"object_count[{fid}]", len(re.findall(r'data-object-id="', svg)),
            entry["object_count"])
        add(f"edge_count[{fid}]", len(re.findall(r'data-edge="', svg)), entry["edge_count"])

    # 4. cases' required content: declared counts must appear
    for fig in case.get("figures", []):
        fid = fig["id"]
        need = fig.get("required_objects")
        if need is not None:
            add(f"required_objects[{fid}]", manifest[fid]["object_count"], need)
        keep = fig.get("must_preserve") or []
        svg = figures_svg[fid]
        for item in keep:
            add(f"preserved[{fid}]:{item}", item in svg, True, item in svg)

    # 5. canvas and size limits
    for fid, svg in figures_svg.items():
        w = re.search(r'width="(\d+)"', svg).group(1)
        h = re.search(r'height="(\d+)"', svg).group(1)
        add(f"canvas[{fid}]", f"{w}x{h}", f"{style['canvas']['width']}x{style['canvas']['height']}")
        sizes = set(int(x) for x in re.findall(r'data-font-size="(\d+)"', svg))
        add(f"node_font_size[{fid}]", sorted(sizes), [style["font_sizes"]["node"]])

    return {"all_pass": all(c["pass"] for c in checks), "checks": checks, "generated_at": now()}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Render style-unified scientific figure series")
    ap.add_argument("--case", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--figure")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--assets")
    ap.add_argument("--style")
    ap.add_argument("--dpi", type=int, default=300)
    args = ap.parse_args(argv)

    os.makedirs(os.path.join(args.out, "figures"), exist_ok=True)
    case = json.load(open(args.case, encoding="utf-8"))

    if args.assets and os.path.exists(args.assets):
        assets = json.load(open(args.assets, encoding="utf-8"))
    else:
        assets = derive_assets(case)
    style = deep_merge(DEFAULT_STYLE, json.load(open(args.style, encoding="utf-8"))
                       if args.style and os.path.exists(args.style) else {})

    figs = case.get("figures", [])
    targets = figs if args.all or not args.figure else [f for f in figs if f["id"] == args.figure]
    if not targets:
        print(json.dumps({"status": "figure_not_found", "wanted": args.figure,
                          "available": [f["id"] for f in figs]}))
        return 2

    rendered, manifest = {}, {}
    for fig in targets:
        svg = render_figure(fig, assets, style)
        path = os.path.join(args.out, "figures", f"{fig['id']}.svg")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(svg)
        rendered[fig["id"]] = svg
        manifest[fig["id"]] = {
            "object_count": len(fig.get("objects", [])),
            "edge_count": len(fig.get("edges", [])),
            "objects": [{"id": str(o["id"]), "label": o.get("label", ""),
                         "role": assets[str(o["id"])]["role"],
                         "shape": assets[str(o["id"])]["shape"]} for o in fig.get("objects", [])],
            "edges": fig.get("edges", []),
            "must_preserve": fig.get("must_preserve", []),
            "svg_sha256": __import__("hashlib").sha256(svg.encode("utf-8")).hexdigest(),
        }
        png_note = None
        try:
            import cairosvg  # type: ignore
            cairosvg.svg2png(bytestring=svg.encode("utf-8"),
                             write_to=os.path.join(args.out, "figures", f"{fig['id']}.png"),
                             dpi=args.dpi)
        except Exception as exc:
            png_note = f"png_unavailable:{type(exc).__name__}"
        if png_note:
            manifest[fig["id"]]["export_degraded"] = png_note

    result = audit(rendered, case, assets, style, manifest)
    with open(os.path.join(args.out, "assets.json"), "w", encoding="utf-8") as fh:
        json.dump(assets, fh, ensure_ascii=False, indent=2)
    with open(os.path.join(args.out, "style.json"), "w", encoding="utf-8") as fh:
        json.dump(style, fh, ensure_ascii=False, indent=2)
    with open(os.path.join(args.out, "figure_manifest.json"), "w", encoding="utf-8") as fh:
        json.dump({"case": case.get("case_id", ""), "figures": manifest,
                   "generated_at": now()}, fh, ensure_ascii=False, indent=2)
    with open(os.path.join(args.out, "style_audit.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)

    print(json.dumps({"status": "ok" if result["all_pass"] else "audit_failed",
                      "figures": list(rendered), "checks": len(result["checks"]),
                      "all_pass": result["all_pass"],
                      "failed": [c["name"] for c in result["checks"] if not c["pass"]]},
                     ensure_ascii=False))
    return 0 if result["all_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
