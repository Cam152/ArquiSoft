"""Dibuja una sesión de terminal guardada (.txt) como una ventana de terminal de Linux (.png) para el artefacto.

Uso (desde la raíz del repo):
    .venv/bin/python p4/evidencias/txt_a_png.py p4/evidencias/rendimiento/E-R1_replica_nueva.txt [...]

Escribe el .png junto a cada .txt. No cambia el contenido: es la misma salida que se guardó, solo que como imagen, con
los colores de la terminal de Ubuntu (fondo berenjena) y letra grande (PLAN_P4 §4.4: "las capturas de terminal deben leerse"). Las líneas que empiezan con "$ "
son comandos y se dibujan después del prompt real del equipo; las que empiezan con "#" (comentarios del archivo) no
se dibujan: su texto va en el pie de la figura. capturar.py usa render() para las capturas que ejecuta en vivo.
"""
import getpass
import socket
import subprocess
import sys
import tempfile
from html import escape
from pathlib import Path

from PIL import Image, ImageChops

USER, HOST = getpass.getuser(), socket.gethostname()
CWD = "~/…/ArquiSoft"       # lo que muestra bash con PROMPT_DIRTRIM=1 en la raíz del repo

CSS = """
body { margin: 0; background: #fff; }
.win { display: inline-block; margin: 14px; border-radius: 12px 12px 6px 6px; overflow: hidden;
       box-shadow: 0 0 0 1px #1d0617, 0 4px 14px rgba(0,0,0,.30); }
.bar { background: #2c2c2c; border-bottom: 1px solid #1a1a1a; height: 38px; display: flex; align-items: center;
       justify-content: center; position: relative; font: 700 14.5px 'Ubuntu Sans','Ubuntu',sans-serif; color: #f2f2f2; }
.btns { position: absolute; right: 12px; top: 9px; display: flex; gap: 9px; }
.btns span { width: 20px; height: 20px; border-radius: 50%; background: #4a4a4a; display: flex; align-items: center;
             justify-content: center; font: 700 12px sans-serif; color: #eee; }
.btns span.x { background: #e95420; color: #fff; }
pre { margin: 0; padding: 12px 18px 16px; white-space: pre-wrap; word-break: break-all; font: 15.5px/1.36 'Ubuntu Sans Mono','Ubuntu Mono','DejaVu Sans Mono',monospace;
      color: #ffffff; background: #300a24; }
.u { color: #8ae234; font-weight: 700; }
.p { color: #729fcf; font-weight: 700; }
.c { font-weight: 700; color: #ffffff; }
.hi { background: #5c3566; color: #fce94f; font-weight: 700; }
"""


def prompt(cmd):
    return (f'<span class="u">{escape(USER)}@{escape(HOST)}</span>:<span class="p">{escape(CWD)}</span>$ '
            f'<span class="c">{escape(cmd)}</span>')


def to_html(lines, highlight=()):
    rows = []
    cols = min(max([len(l) for l in lines if not l.startswith("$ ")] + [96]), 160)
    for line in lines:
        if line.startswith("$ "):
            rows.append(prompt(line[2:]))
        else:
            e = escape(line)
            if any(h in line for h in highlight):
                e = f'<span class="hi">{e}</span>'
            rows.append(e)
    title = f"{escape(USER)}@{escape(HOST)}: {escape(CWD)}"
    return (f"<!DOCTYPE html><html><head><meta charset='utf-8'><style>{CSS}</style></head><body><div class='win'>"
            f"<div class='bar'>{title}<div class='btns'><span>–</span><span>□</span><span class='x'>×</span></div></div>"
            f"<pre style='width:{cols}ch'>{chr(10).join(rows)}</pre></div></body></html>")


def render(lines, out, highlight=()):
    """lines: líneas de la sesión ("$ comando" y su salida). highlight: textos cuyas líneas se resaltan."""
    # Como una terminal real: el ancho lo fija la salida más ancha (entre 96 y 160 columnas) y los comandos largos
    # pasan a la línea siguiente en vez de cortarse.
    cols = min(max([len(l) for l in lines if not l.startswith("$ ")] + [96]), 160)
    width = int(cols * 8.7) + 120
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "t.html"
        src.write_text(to_html(lines, highlight), encoding="utf-8")
        subprocess.run(["google-chrome", "--headless", "--disable-gpu", "--hide-scrollbars", f"--user-data-dir={tmp}/p",
                        "--force-device-scale-factor=2", f"--window-size={max(width, 760)},{len(lines) * 23 + 220}",
                        f"--screenshot={out}", src.as_uri()], check=True, capture_output=True)
    img = Image.open(out).convert("RGB")
    bbox = ImageChops.difference(img, Image.new("RGB", img.size, "white")).getbbox()
    img.crop((max(bbox[0] - 10, 0), max(bbox[1] - 10, 0), bbox[2] + 10, bbox[3] + 10)).save(out)
    print(out)


def convert(txt):
    lines = [l for l in txt.read_text(encoding="utf-8").rstrip("\n").split("\n") if not l.startswith("#")]
    while lines and not lines[0].strip():
        lines.pop(0)
    render(lines, txt.with_suffix(".png"))


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        convert(Path(arg))
