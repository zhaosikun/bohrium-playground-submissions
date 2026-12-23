"""Negative control: prove the inheritance checks can fail.

A deck that ignores the template must be rejected. This builds one on purpose
(default blank layout, hard-coded non-theme font, hard-coded colour, 9 pt text)
and prints which checks catch it. Every one of those checks is a real signal;
none of them is a tautology.

    python negative_control.py [--template examples/academic_template.pptx]
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts"))
import apply_template as T  # noqa: E402

from pptx import Presentation  # noqa: E402
from pptx.dml.color import RGBColor  # noqa: E402
from pptx.util import Inches, Pt  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--template", default=os.path.join(HERE, "..", "examples",
                                                       "academic_template.pptx"))
    ap.add_argument("--out", default=os.path.join(HERE, "..", "out_negative"))
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    profile = T.inspect_template(a.template)
    prs = Presentation()                     # deliberately NOT the template
    slide = prs.slides.add_slide(prs.slide_layouts[6])   # Blank
    box = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(1))
    run = box.text_frame.paragraphs[0].add_run()
    run.text = "Hard-coded font and colour"
    run.font.name = "Comic Sans MS"
    run.font.size = Pt(9)
    run.font.color.rgb = RGBColor(0x12, 0x34, 0x56)
    bad = os.path.join(a.out, "bad_deck.pptx")
    prs.save(bad)

    result = T.verify(bad, profile, used=[{"slide": 1}],
                      safe=(0, 0, profile["slide_width_emu"], profile["slide_height_emu"]),
                      template_path=a.template)
    detected = [c["name"] for c in result["checks"] if not c["pass"]]
    print(json.dumps({"all_pass": result["all_pass"], "detected": detected,
                      "expected_all_pass": False}, ensure_ascii=False))
    with open(os.path.join(a.out, "negative_check.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    return 0 if (not result["all_pass"] and len(detected) >= 3) else 1


if __name__ == "__main__":
    sys.exit(main())
