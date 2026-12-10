"""Convierte GUIA_ESTUDIO_L8.md en GUIA_ESTUDIO_L8_movil.pdf (formato para celular).

Uso (desde la raíz del repo): .venv/bin/python lab8/build_guia.py
Requiere markdown-it-py (.venv) y google-chrome.
"""
import subprocess
from pathlib import Path

from markdown_it import MarkdownIt

HERE = Path(__file__).resolve().parent
SRC = HERE / "GUIA_ESTUDIO_L8.md"
HTML = HERE / "GUIA_ESTUDIO_L8_movil.html"
PDF = HERE / "GUIA_ESTUDIO_L8_movil.pdf"

CSS = """
@page { size: 108mm 192mm; margin: 7mm 6mm; }
body { font-family: 'Liberation Sans', Helvetica, Arial, sans-serif; font-size: 9pt;
       line-height: 1.45; color: #000; }
h1, h2, h3 { color: #000; font-weight: 700; break-after: avoid; }
h1 { font-size: 15pt; margin: 0 0 6px; }
h2 { font-size: 12.5pt; border-bottom: 1px solid #000; padding-bottom: 3px; margin-top: 16px; }
h3 { font-size: 10.5pt; margin-top: 12px; }
hr { border: none; margin: 0; break-after: page; }
table { border-collapse: collapse; width: 100%; margin: 6px 0 10px; font-size: 8pt; break-inside: avoid; }
h3:has(+ table) { break-after: avoid; }
th, td { border: 1px solid #bbb; padding: 3px 5px; vertical-align: top; text-align: left; }
th { font-weight: 700; background: #f0f0f0; }
code { font-family: 'DejaVu Sans Mono', monospace; font-size: 7.6pt; background: #f0f0f0;
       padding: 0 3px; border-radius: 2px; }
pre { background: #f4f4f4; border-radius: 3px; padding: 6px 7px; white-space: pre-wrap;
      break-inside: avoid; }
pre code { background: none; padding: 0; font-size: 7.2pt; line-height: 1.35; }
blockquote { margin: 6px 0; padding: 4px 8px; border-left: 3px solid #000; background: #f6f6f6; }
blockquote p { margin: 4px 0; }
ul, ol { padding-left: 16px; }
li { margin: 2px 0; }
img { display: block; width: 100%; margin: 6px 0; border: 1px solid #ccc; break-inside: avoid; }
p:has(+ pre), p:has(+ table) { break-after: avoid; }
"""

md = MarkdownIt("commonmark").enable("table")
body = md.render(SRC.read_text(encoding="utf-8"))
HTML.write_text(
    f"<!DOCTYPE html><html lang='es'><head><meta charset='utf-8'><title>Guía de estudio · Laboratorio 8</title>"
    f"<style>{CSS}</style></head><body>{body}</body></html>",
    encoding="utf-8",
)
subprocess.run(
    ["google-chrome", "--headless", "--disable-gpu", "--no-pdf-header-footer",
     f"--print-to-pdf={PDF}", HTML.as_uri()],
    check=True, capture_output=True,
)
HTML.unlink()
print("PDF:", PDF)
