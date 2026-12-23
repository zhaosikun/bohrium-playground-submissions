"""Self-test fixture: build the example academic template from scratch.

Run this if examples/academic_template.pptx is missing. The fixture is a plain
python-pptx presentation with a 16:9 page; the default theme supplies Calibri as
major/minor font and the standard accent colours, which is what the inheritance
checks are written against.

    python make_example_template.py            # writes example_template.pptx
"""
import os

from pptx import Presentation
from pptx.util import Emu

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "academic_template.pptx")


def main():
    prs = Presentation()
    prs.slide_width = Emu(12192000)   # 13.333 in, 16:9
    prs.slide_height = Emu(6858000)   # 7.5 in
    prs.save(OUT)
    print(f"wrote {OUT} ({os.path.getsize(OUT)} bytes, "
          f"{len(prs.slide_layouts)} layouts)")


if __name__ == "__main__":
    main()
