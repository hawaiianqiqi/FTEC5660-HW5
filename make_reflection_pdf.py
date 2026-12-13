"""Build REFLECTION.pdf from REFLECTION.md (HTML -> Edge headless -> PDF).

Then checks the result with pymupdf: page count, that every page has text,
that no line runs past the margins, and that no page is nearly empty.
"""
import re
import subprocess
import sys
from pathlib import Path

import markdown
import pymupdf

ROOT = Path(__file__).parent
MD = ROOT / "REFLECTION.md"
HTML = ROOT / "_reflection.html"
PDF = ROOT / "REFLECTION.pdf"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"

CSS = """
@page { size: A4; margin: 19mm 30mm 17mm 30mm; }
* { box-sizing: border-box; }
html { lang: en; }
body {
  font-family: "Cambria", "Charter", "Georgia", serif;
  font-size: 11.8pt; line-height: 1.55; color: #1b1b1b;
  margin: 0; text-align: justify; hyphens: auto;
}
header { margin-bottom: 16pt; padding-bottom: 9pt;
         border-bottom: 0.7pt solid #cfcfcf; }
h1 { font-family: "Segoe UI", "Helvetica Neue", sans-serif;
     font-size: 18.5pt; font-weight: 600; letter-spacing: -0.15pt;
     margin: 0 0 6pt 0; color: #111; text-align: left; }
.meta { font-family: "Segoe UI", "Helvetica Neue", sans-serif;
        font-size: 9.2pt; color: #5f5f5f; line-height: 1.5;
        letter-spacing: 0.015em; text-align: left; }
.meta span { display: inline-block; margin-right: 14pt; }
p { margin: 0 0 8.6pt 0; orphans: 2; widows: 2; }
p + p { text-indent: 0; }
strong { font-weight: 600; color: #111; }
code { font-family: "Consolas", "Menlo", monospace; font-size: 9.6pt;
       background: #f2f2f2; padding: 0 1.6pt; border-radius: 1.5pt; }
em { font-style: italic; }
p > strong:first-child { color: #1a3a5c; }
"""


def build_html() -> str:
    text = MD.read_text(encoding="utf-8")
    body = markdown.markdown(text, extensions=["extra"])
    # the reflection has a single H1; move it into the header block
    body = re.sub(r"^<h1>(.*?)</h1>\s*", "", body, flags=re.S)
    title = "Reflection: working with an agent"
    header = f"""
    <header>
      <h1>{title}</h1>
      <div class="meta">
        <span>邱子涵 (Qiu Zihan)</span>
        <span>2022150901014</span>
        <span>SEEM5660 Homework 5, Task 3</span>
      </div>
    </header>"""
    return (
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
        f"<title>{title}</title><style>{CSS}</style></head><body>"
        f"{header}{body}</body></html>"
    )


def to_pdf() -> None:
    HTML.write_text(build_html(), encoding="utf-8")
    subprocess.run([EDGE, "--headless", "--disable-gpu", "--no-pdf-header-footer",
                    f"--print-to-pdf={PDF}", HTML.as_uri()],
                   check=True, capture_output=True, timeout=180)


def number_pages() -> None:
    doc = pymupdf.open(PDF)
    n = len(doc)
    for i, page in enumerate(doc, start=1):
        w, h = page.rect.width, page.rect.height
        page.insert_text((w / 2 - 22, h - 26), f"{i} / {n}", fontsize=8.2,
                         fontname="helv", color=(0.45, 0.45, 0.45))
    doc.save(str(PDF), incremental=True, encryption=pymupdf.PDF_ENCRYPT_KEEP)
    doc.close()


def check() -> int:
    doc = pymupdf.open(PDF)
    problems = 0
    left = right = 30 * 72 / 25.4                     # 32 mm margins
    print(f"pages: {len(doc)}")
    for i, page in enumerate(doc, start=1):
        text = page.get_text().strip()
        blocks = page.get_text("blocks")
        widest = max((b[2] for b in blocks), default=0)
        width = page.rect.width
        chars = len(text)
        flag = ""
        if chars < 200:
            flag, problems = "  <-- looks almost empty", problems + 1
        if widest > width - left + 6:
            flag, problems = flag + "  <-- text past the right margin", problems + 1
        print(f"  p{i}: {chars:>5} chars, widest block ends at "
              f"{widest:.0f}pt of {width:.0f}pt{flag}")
        if i == len(doc) and chars < 400:
            print("  (last page is short, which is fine for an essay)")
    fonts = set()
    for page in doc:
        for f in page.get_fonts():
            fonts.add(f[3])
    print("fonts:", ", ".join(sorted(fonts)))
    doc.close()
    return problems


if __name__ == "__main__":
    to_pdf()
    number_pages()
    bad = check()
    print("RESULT:", "ok" if bad == 0 else f"{bad} problem(s)")
    sys.exit(1 if bad else 0)
