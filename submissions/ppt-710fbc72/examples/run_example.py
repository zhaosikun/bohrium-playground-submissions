"""Self-test: template inheritance on the example paper.

Builds the fixture template into a local _build directory, runs the real
apply_template.py against it with the bundled example paper, prints the
verification summary, and removes everything it created so the package keeps
only text files.

    python run_example.py
"""
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
BUILD = os.path.join(HERE, "_build")


def main():
    os.makedirs(BUILD, exist_ok=True)
    try:
        template = os.path.join(BUILD, "academic_template.pptx")
        out = os.path.join(BUILD, "out")

        from pptx import Presentation
        from pptx.util import Emu
        prs = Presentation()
        prs.slide_width = Emu(12192000)
        prs.slide_height = Emu(6858000)
        prs.save(template)

        proc = subprocess.run(
            [sys.executable, os.path.join(PKG, "scripts", "apply_template.py"),
             "--template", template,
             "--paper", os.path.join(HERE, "paper_excerpt.md"),
             "--out", out],
            capture_output=True, text=True, encoding="utf-8", errors="replace")
        print(proc.stdout.strip() or proc.stderr.strip()[-800:])
        report = os.path.join(out, "inheritance_check.json")
        if os.path.exists(report):
            with open(report, encoding="utf-8") as fh:
                data = json.load(fh)
            print("checks:")
            for c in data["checks"]:
                print(f"  {'pass' if c['pass'] else 'FAIL'}  {c['name']}")
        return proc.returncode
    finally:
        shutil.rmtree(BUILD, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
