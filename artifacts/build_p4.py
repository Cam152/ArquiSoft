"""Une las secciones del artefacto del Prototipo 4 y genera p4_1b.md, p4_1b.html y p4_1b.pdf (PLAN_P4 §4).

Uso (desde la raíz del repo):
    .venv/bin/python artifacts/build_p4.py            # p4_1b.md y p4_1b.pdf
    .venv/bin/python artifacts/build_p4.py --md       # solo p4_1b.md
    .venv/bin/python artifacts/build_p4.py --check    # lista qué secciones faltan o siguen pendientes, sin escribir nada

Cada sección es un archivo de p4/secciones/ con el nombre del índice del PLAN_P4 §4.2; cada autor edita solo los suyos,
así que no hay conflictos. Este script los une en el orden del enunciado (§3.1), agrega los títulos de nivel 2 que no son de
nadie ("3. Estructuras arquitectónicas" y "4. Atributos de calidad") y, si un archivo todavía no existe, deja su título
con la marca "pendiente" para que se note en el PDF. **p4_1b.md es generado: no se edita a mano.**

Las rutas de figuras y enlaces se escriben relativas a la sección (p4/secciones/, p. ej. ../perf/charts/r2_cache.png o
../evidencias/E-C3_nodo_apagado.png); el script las reescribe para que sigan funcionando desde artifacts/p4_1b.md. Las figuras grandes pueden ir en página horizontal con <div class="land">…</div> (estilo del Lab 8).
Requiere markdown-it-py (.venv) y google-chrome, como lab8/build_pdf.py.
"""
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SECTIONS = HERE.parent / "p4" / "secciones"
OUT_MD = HERE / "p4_1b.md"
OUT_HTML = HERE / "p4_1b.html"
OUT_PDF = HERE / "p4_1b.pdf"

# (archivo, título que se pone si falta, autor según el PLAN_P4 §4.2). Un título None = archivo opcional sin título propio.
INDEX = [
    ("00_portada.md", "# Prototipo 4 — Equipo 1b", "Esteban"),
    ("01_equipo.md", "## 1. Equipo", "Esteban"),
    ("02_sistema.md", "## 2. Sistema de software", "Maicol"),
    (None, "## 3. Estructuras arquitectónicas", None),
    ("03_1_cc.md", "### 3.1 Estructura de componentes y conectores (C&C)", "Miguel"),
    ("03_2_despliegue.md", "### 3.2 Estructura de despliegue", "Esteban"),
    ("03_3_capas.md", "### 3.3 Estructura por capas", "Camilo"),
    ("03_4_descomposicion.md", "### 3.4 Estructura de descomposición", "Miguel"),
    (None, "## 4. Atributos de calidad", None),
    ("04_1_seguridad.md", "### 4.1 Seguridad", "Cristian"),
    ("04_2_rendimiento.md", "### 4.2 Rendimiento y escalabilidad", "Maicol"),
    ("04_3_confiabilidad.md", "### 4.3 Confiabilidad", "Camilo"),
    ("04_4_interoperabilidad.md", "### 4.4 Interoperabilidad", "Miguel"),
    # 05_conclusiones.md queda fuera: el enunciado (§3.1) no pide conclusiones.
]

LINK = re.compile(r'(!?\[[^\]]*\]\(|src=")([^)"\s]+)')


def relink(text):
    """Reescribe los enlaces relativos de una sección (p4/secciones/) para que funcionen desde artifacts/."""
    def fix(m):
        url = m.group(2)
        if re.match(r"^(https?:|#|mailto:|/)", url):
            return m.group(0)
        return m.group(1) + os.path.relpath(os.path.normpath(SECTIONS / url), HERE)
    return LINK.sub(fix, text)


FIG_DEF = re.compile(r"(?:<figcaption>|\*\*)Figura (\d+)\.")
FIG_REF = re.compile(r"\b(Figuras? )(\d+(?:(?:, | y )\d+)*)")


def renumber(text, start):
    """Numeración continua de figuras (PLAN_P4 §4.4). Cada autor numera las suyas como quiera dentro de su sección;
    aquí se renumeran en el orden en que aparecen sus pies ("<figcaption>Figura n." o "**Figura n.**") y se corrigen
    las menciones de la misma sección. Devuelve el texto y el siguiente número libre."""
    mapping = {}
    for m in FIG_DEF.finditer(re.sub(r"<!--.*?-->", "", text, flags=re.S)):
        if m.group(1) not in mapping:
            mapping[m.group(1)] = str(start + len(mapping))

    def fix(m):
        return m.group(1) + re.sub(r"\d+", lambda n: mapping.get(n.group(0), n.group(0)), m.group(2))

    return FIG_REF.sub(fix, text), start + len(mapping)


PENDING = re.compile(r"_\(pendiente[^)]*\)_|\|\s*\|\s*\|\s*$", re.M)

CSS = """
@page { size: A4; margin: 14mm 15mm; }
body { font-family: 'Liberation Sans', Helvetica, Arial, sans-serif; font-size: 10.5pt; line-height: 1.5; color: #000; }
h1, h2, h3, h4 { color: #000; font-weight: 700; page-break-after: avoid; }
h1 { font-size: 20pt; border-bottom: 1px solid #d0d7de; padding-bottom: 6px; margin: 0 0 12px; }
h2 { font-size: 15pt; border-bottom: 1px solid #d0d7de; padding-bottom: 4px; margin-top: 22px; }
h3 { font-size: 12.5pt; margin-top: 18px; }
h4 { font-size: 11pt; margin-top: 14px; }
p:has(+ pre), p:has(+ p > img), p:has(+ table), p:has(+ figure) { page-break-after: avoid; }
table { border-collapse: collapse; width: 100%; margin: 8px 0 12px; font-size: 9.5pt; }
tr { page-break-inside: avoid; }
th, td { border: 1px solid #d0d7de; padding: 4px 8px; vertical-align: top; text-align: left; }
th { font-weight: 700; background: #f6f8fa; }
code { font-family: 'DejaVu Sans Mono', monospace; font-size: 8.6pt; background: #f2f2f2; padding: 1px 4px; border-radius: 3px; }
pre { background: #f6f8fa; border-radius: 4px; padding: 10px 12px; white-space: pre-wrap; }
pre code { background: none; padding: 0; font-size: 8.2pt; line-height: 1.4; }
img { display: block; max-width: 100%; max-height: 235mm; margin: 8px auto; page-break-inside: avoid; }
@page land { size: A4 landscape; margin: 10mm 12mm; }
.land { page: land; break-before: page; break-after: page; }
.land img { max-height: 172mm; width: auto; max-width: 100%; margin: 2px auto; }
figure { margin: 10px 0 14px; break-inside: avoid; }
figure img { margin: 0 auto; }
figure.shot img { border: 1px solid #000; border-radius: 3px; }
figure.chart img { max-width: 96%; }
figcaption { font-size: 9pt; text-align: center; margin-top: 5px; }
blockquote { margin: 10px 0; padding: 6px 12px; border-left: 3px solid #000; background: #f6f6f6; }
.pendiente { color: #b00020; font-style: italic; }
"""


def assemble():
    parts, report = [
        "<!-- p4_1b.md · GENERADO por artifacts/build_p4.py a partir de p4/secciones/ (PLAN_P4 §4.2). "
        "No se edita a mano: se edita la sección y se vuelve a correr el script. -->"
    ], []
    next_fig = 1
    for name, title, author in INDEX:
        if name is None:
            parts.append(title)
            continue
        path = SECTIONS / name
        if not path.exists():
            parts.append(f"{title}\n\n_(pendiente: {author}; falta p4/secciones/{name})_")
            report.append(f"FALTA      {name:28} ({author})")
            continue
        text = path.read_text(encoding="utf-8").strip()
        n_pending = len(PENDING.findall(re.sub(r"<!--.*?-->", "", text, flags=re.S)))
        report.append(f"{'PENDIENTE' if n_pending else 'ok':10} {name:28} ({author}){f' · {n_pending} marcas o filas vacías' if n_pending else ''}")
        text, next_fig = renumber(relink(text), next_fig)
        parts.append(text)
    return "\n\n".join(parts) + "\n", report


def to_pdf(md_text):
    from markdown_it import MarkdownIt

    md = MarkdownIt("commonmark", {"html": True}).enable("table")
    body = md.render(md_text).replace("<em>(pendiente", '<em class="pendiente">(pendiente')
    OUT_HTML.write_text(
        "<!DOCTYPE html><html lang='es'><head><meta charset='utf-8'><title>p4_1b</title>"
        f"<style>{CSS}</style></head><body>{body}</body></html>",
        encoding="utf-8",
    )
    subprocess.run(
        ["google-chrome", "--headless", "--disable-gpu", "--no-pdf-header-footer",
         f"--print-to-pdf={OUT_PDF}", OUT_HTML.as_uri()],
        check=True, capture_output=True,
    )


def main():
    text, report = assemble()
    print("\n".join(report))
    if "--check" in sys.argv:
        return
    OUT_MD.write_text(text, encoding="utf-8")
    print("MD: ", OUT_MD)
    if "--md" not in sys.argv:
        to_pdf(text)
        print("PDF:", OUT_PDF)


if __name__ == "__main__":
    main()
