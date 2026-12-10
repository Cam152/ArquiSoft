"""Convierte l8_1b.md en l8_1b.pdf.

Uso (desde la raíz del repo):
    .venv/bin/python lab8/build_pdf.py
Requiere markdown-it-py (.venv) y google-chrome.
"""
import subprocess
from pathlib import Path

from markdown_it import MarkdownIt

HERE = Path(__file__).resolve().parent
SRC = HERE / "l8_1b.md"
HTML = HERE / "l8_1b.html"
PDF = HERE / "l8_1b.pdf"

CSS = """
@page { size: A4; margin: 14mm 15mm; }
body { font-family: 'Liberation Sans', Helvetica, Arial, sans-serif; font-size: 10.5pt;
       line-height: 1.5; color: #000; }
h1, h2, h3 { color: #000; font-weight: 700; page-break-after: avoid; }
h1 { font-size: 20pt; border-bottom: 1px solid #d0d7de; padding-bottom: 6px; margin: 0 0 12px; }
h2 { font-size: 15pt; border-bottom: 1px solid #d0d7de; padding-bottom: 4px; margin-top: 22px; }
h3 { font-size: 12pt; margin-top: 16px; }
p:has(+ pre), p:has(+ p > img), p:has(+ table) { page-break-after: avoid; }
table { border-collapse: collapse; width: 100%; margin: 8px 0 12px; page-break-inside: avoid; }
th, td { border: 1px solid #d0d7de; padding: 5px 9px; vertical-align: top; text-align: left; }
th { font-weight: 700; }
code { font-family: 'DejaVu Sans Mono', monospace; font-size: 8.8pt;
       background: #f2f2f2; padding: 1px 4px; border-radius: 3px; }
pre { background: #f6f8fa; border-radius: 4px; padding: 10px 12px; white-space: pre-wrap; }
pre code { background: none; padding: 0; font-size: 8.3pt; line-height: 1.4; }
img { display: block; max-width: 100%; max-height: 235mm; margin: 8px auto; page-break-inside: avoid; }

/* Vistas en página horizontal completa */
@page land { size: A4 landscape; margin: 10mm 12mm; }
.land { page: land; break-before: page; break-after: page; }
.land h3 { margin: 0 0 4px; }
.land img { max-height: 172mm; width: auto; max-width: 100%; margin: 2px auto; }
/* Figuras con pie numerado */
figure { margin: 10px 0 14px; break-inside: avoid; }
figure img { margin: 0 auto; }
figure.shot img { border: 1px solid #000; border-radius: 3px; }
figure.chart img { max-width: 92%; }
figcaption { font-size: 9pt; text-align: center; margin-top: 5px; }
.keep { break-inside: avoid; }
h2 + .keep, h3 + figure { break-before: avoid; }
blockquote { margin: 10px 0; padding: 6px 12px; border-left: 3px solid #000; background: #f6f6f6; }
blockquote p { margin: 4px 0; }
"""

md = MarkdownIt("commonmark").enable("table")
body = md.render(SRC.read_text(encoding="utf-8"))
HTML.write_text(
    f"<!DOCTYPE html><html lang='es'><head><meta charset='utf-8'><title>l8_1b</title>"
    f"<style>{CSS}</style></head><body>{body}</body></html>",
    encoding="utf-8",
)
subprocess.run(
    ["google-chrome", "--headless", "--disable-gpu", "--no-pdf-header-footer",
     f"--print-to-pdf={PDF}", HTML.as_uri()],
    check=True, capture_output=True,
)
print("PDF:", PDF)
