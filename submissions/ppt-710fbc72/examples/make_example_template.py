"""Self-test fixture: build the example academic template next to this file.

Submission packages may only carry text, so the template used by the examples is
generated at run time instead of being shipped as a .pptx. It is written to a
plain subdirectory (not a mkdtemp path, which some sandboxes deny) and removed on
exit unless --keep is given.

    python make_example_template.py                 # build, print, remove
    python make_example_template.py --keep          # leave it for manual runs
    python make_example_template.py --out FILE      # write somewhere specific
"""
import argparse
import os
import shutil

from pptx import Presentation
from pptx.util import Emu

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DIR = os.path.join(HERE, "_build")


def build(path):
    prs = Presentation()
    prs.slide_width = Emu(12192000)   # 13.333 in, 16:9
    prs.slide_height = Emu(6858000)   # 7.5 in
    prs.save(path)
    return path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None, help="explicit target file")
    ap.add_argument("--keep", action="store_true", help="keep the generated file")
    a = ap.parse_args()

    if a.out:
        build(a.out)
        print(f"wrote {a.out} ({os.path.getsize(a.out)} bytes)")
        return 0

    d = os.path.join(DEFAULT_DIR)
    os.makedirs(d, exist_ok=True)
    target = os.path.join(d, "academic_template.pptx")
    try:
        build(target)
        print(f"built a fixture at {target} ({os.path.getsize(target)} bytes, 16:9, "
              f"{len(Presentation(target).slide_layouts)} layouts)")
        if a.keep:
            print("kept for manual runs; delete the _build directory when done")
            return 0
    finally:
        if not a.keep:
            shutil.rmtree(d, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
