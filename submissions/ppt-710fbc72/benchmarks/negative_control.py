"""Negative control: prove the inheritance checks can fail.

A deck that ignores the template must be rejected. This builds the fixture
template into a local build directory, makes a deck that deliberately ignores it
(default blank layout, hard-coded non-theme font, hard-coded colour, 9 pt text),
prints which checks catch it, and removes the build directory so the package
keeps only text files.

    python negative_control.py
"""
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts"))
import apply_template as T  # noqa: E402

from pptx import Presentation  # noqa: E402
from pptx.dml.color import RGBColor  # noqa: E402
from pptx.util import Emu, Inches, Pt  # noqa: E402

BUILD = os.path.join(HERE, "_build")


def main():
    os.makedirs(BUILD, exist_ok=True)
    try:
        template = os.path.join(BUILD, "academic_template.pptx")
        prs0 = Presentation()
        prs0.slide_width = Emu(12192000)
        prs0.slide_height = Emu(6858000)
        prs0.save(template)
        profile = T.inspect_template(template)

        prs = Presentation()                     # deliberately NOT the template
        slide = prs.slides.add_slide(prs.slide_layouts[6])   # Blank
        box = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(1))
        run = box.text_frame.paragraphs[0].add_run()
        run.text = "Hard-coded font and colour"
        run.font.name = "Comic Sans MS"
        run.font.size = Pt(9)
        run.font.color.rgb = RGBColor(0x12, 0x34, 0x56)
        bad = os.path.join(BUILD, "bad_deck.pptx")
        prs.save(bad)

        result = T.verify(bad, profile, used=[{"slide": 1}],
                          safe=(0, 0, profile["slide_width_emu"], profile["slide_height_emu"]),
                          template_path=template)
        detected = [c["name"] for c in result["checks"] if not c["pass"]]
        print(json.dumps({"all_pass": result["all_pass"], "detected": detected,
                          "expected_all_pass": False,
                          "note": "the deck intentionally ignores the template; checks must catch it"},
                         ensure_ascii=False))
        return 0 if (not result["all_pass"] and len(detected) >= 3) else 1
    finally:
        shutil.rmtree(BUILD, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
