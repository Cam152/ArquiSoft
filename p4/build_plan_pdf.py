"""Convierte p4/PLAN_P4.md en p4/PLAN_P4.pdf.

Uso (desde la raíz del repo):
    .venv/bin/python p4/build_plan_pdf.py
Requiere markdown-it-py (.venv) y google-chrome.
"""
import subprocess
from pathlib import Path

from markdown_it import MarkdownIt

HERE = Path(__file__).resolve().parent
SRC = HERE / "PLAN_P4.md"
HTML = HERE / "PLAN_P4.html"
PDF = HERE / "PLAN_P4.pdf"

CSS = """
@page { size: A4; margin: 14mm 14mm 16mm; }
body { font-family: 'Liberation Sans', Helvetica, Arial, sans-serif; font-size: 10pt;
       line-height: 1.45; color: #1a1a1a; }
h1 { font-size: 20pt; color: #0b3d6b; border-bottom: 3px solid #0b3d6b; padding-bottom: 6px; margin: 0 0 10px; }
h2 { font-size: 14.5pt; color: #0b3d6b; border-bottom: 1px solid #b8c7d9; padding-bottom: 3px;
     margin-top: 22px; page-break-after: avoid; }
h3 { font-size: 11.5pt; color: #12507f; margin: 16px 0 6px; page-break-after: avoid; }
h2#s3, h2#s4, h2#s5 { break-before: page; }
hr { display: none; }
p:has(+ table), p:has(+ pre), h3 + p { page-break-after: avoid; }
table { border-collapse: collapse; width: 100%; margin: 6px 0 12px; font-size: 9pt; }
tr { page-break-inside: avoid; }
th, td { border: 1px solid #c9d3df; padding: 4px 7px; vertical-align: top; text-align: left; }
th { background: #e8eef5; font-weight: 700; }
tbody tr:nth-child(even) td { background: #f7f9fb; }
td[style*="center"], th[style*="center"] { text-align: center !important; }
code { font-family: 'DejaVu Sans Mono', monospace; font-size: 8.3pt; background: #eef1f4;
       padding: 0 3px; border-radius: 3px; }
pre { background: #f4f6f8; border: 1px solid #dde3ea; border-radius: 4px; padding: 8px 10px;
      white-space: pre-wrap; page-break-inside: avoid; }
pre code { background: none; padding: 0; font-size: 8pt; line-height: 1.35; }
strong { color: #000; }
ul, ol { margin: 4px 0 10px; padding-left: 20px; }
li { margin: 2px 0; }
"""

md = MarkdownIt("commonmark").enable("table")
body = md.render(SRC.read_text(encoding="utf-8"))
# Secciones largas (reparto y cronograma) empiezan en página nueva.
body = body.replace("<h2>3. Reparto", "<h2 id='s3'>3. Reparto").replace("<h2>4. El artefacto", "<h2 id='s4'>4. El artefacto").replace("<h2>5. Cronograma", "<h2 id='s5'>5. Cronograma")
HTML.write_text(
    "<!DOCTYPE html><html lang='es'><head><meta charset='utf-8'><title>Plan P4 · Equipo 1b</title>"
    f"<style>{CSS}</style></head><body>{body}</body></html>",
    encoding="utf-8",
)
subprocess.run(
    ["google-chrome", "--headless", "--disable-gpu", "--no-pdf-header-footer",
     f"--print-to-pdf={PDF}", HTML.as_uri()],
    check=True, capture_output=True,
)
HTML.unlink()
print(PDF)
