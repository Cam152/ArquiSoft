"""Genera las cuatro vistas de arquitectura del Prototipo 4 con las convenciones gráficas del P3.

Uso (desde la raíz del repo):
    .venv/bin/python p4/gen_diagramas.py            # las cuatro vistas
    .venv/bin/python p4/gen_diagramas.py cc capas   # solo las nombradas (cc, despliegue, capas, descomposicion)

Salida: artifacts/p4_cc.png, p4_despliegue.png, p4_capas.png y p4_descomposicion.png (mismos nombres que las del P3),
y el HTML de cada una en p4/diagramas/ por si se quiere ajustar a mano. Cada vista se dibuja en HTML y SVG y se
captura con google-chrome en modo headless (como build_p4.py); PIL recorta el borde blanco.

Convenciones del P3 que se conservan: un color por nivel (-rp borde, -fr presentación, -or orquestación, -lo lógica,
-as asincronía, -db datos), actores externos en azul oscuro, "component-N" y puertos pN numerados, bola y socket en
el servidor de cada conector, color por protocolo y leyenda de convenciones al pie. Lo nuevo del P4 va marcado.
Los datos salen de k8s/ (réplicas, Services, nodos) y de las secciones 3.1 y 3.4.
"""
import subprocess
import sys
import tempfile
from html import escape
from pathlib import Path

from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "artifacts"
HTML_DIR = ROOT / "p4" / "diagramas"
SCALE = 2

# ---------------------------------------------------------------- paleta (la del P3, más -io y la plataforma k3s)
K = {
    "rp": ("#fde3e3", "#c0392b"),
    "fr": ("#ece6f8", "#6f42c1"),
    "or": ("#fff3d6", "#c98a00"),
    "lo": ("#e0f2e6", "#2e8b57"),
    "as": ("#fbe1ee", "#b5367a"),
    "db": ("#fde7cf", "#c46a0a"),
    "io": ("#dcf1f4", "#12808f"),
    "k8": ("#eceff3", "#5b6573"),
}
NAVY = "#1f2a5c"
C_REST, C_GQL, C_SSE, C_HTTP, C_AMQP, C_DB, C_DNS = "#26357a", "#d35400", "#138a5b", "#1a7f8e", "#b5367a", "#5b6573", "#5b6573"
NEW = "#c0392b"

FONT = "'Ubuntu Sans','Inter','Noto Sans','DejaVu Sans',sans-serif"
MONO = "'Ubuntu Sans Mono','DejaVu Sans Mono',monospace"

BASE_CSS = f"""
* {{ box-sizing: border-box; }}
body {{ margin: 0; background: #fff; font-family: {FONT}; color: #1d2433; }}
.abs {{ position: absolute; }}
.tag {{ display: inline-block; font-size: 10.5px; font-weight: 700; letter-spacing: .4px; color: #fff; background: {NEW};
        border-radius: 3px; padding: 1px 5px; }}
.port {{ position: absolute; background: {NAVY}; color: #fff; font-size: 11px; font-weight: 700; border-radius: 3px;
         height: 18px; line-height: 18px; padding: 0 4px; transform: translate(-50%, -50%); white-space: nowrap; z-index: 5; }}
.lbl {{ position: absolute; background: #fff; border: 1.6px solid; border-radius: 5px; font-size: 13px; font-weight: 700;
        padding: 1px 9px; white-space: nowrap; z-index: 4; }}
.legend {{ border: 1.5px solid #d5dbe3; border-radius: 14px; padding: 14px 22px; font-size: 14.5px; }}
.legend .row {{ display: flex; flex-wrap: wrap; gap: 10px 34px; align-items: center; margin: 4px 0 8px; }}
.legend .it {{ display: flex; align-items: center; gap: 9px; }}
.legend .sw {{ width: 30px; height: 20px; border-radius: 5px; border: 2px solid; }}
.legend .note {{ font-size: 12.5px; color: #4a5263; margin-top: 4px; }}
"""

ICON = ('<svg width="26" height="26" viewBox="0 0 26 26" style="position:absolute;left:10px;top:10px">'
        '<rect x="6" y="2" width="18" height="22" rx="2" fill="none" stroke="{c}" stroke-width="1.8"/>'
        '<rect x="2" y="6" width="9" height="5" rx="1" fill="{f}" stroke="{c}" stroke-width="1.8"/>'
        '<rect x="2" y="15" width="9" height="5" rx="1" fill="{f}" stroke="{c}" stroke-width="1.8"/></svg>')


def icon(kind):
    f, c = K[kind]
    return ICON.format(c=c, f=f)


def page(width, body, css=""):
    return (f"<!DOCTYPE html><html lang='es'><head><meta charset='utf-8'><style>{BASE_CSS}{css}"
            f"body{{width:{width}px}}</style></head><body>{body}</body></html>")


def render(name, html, width, height):
    """Escribe el HTML, lo captura con Chrome y recorta el blanco sobrante."""
    HTML_DIR.mkdir(parents=True, exist_ok=True)
    src = HTML_DIR / f"{name}.html"
    src.write_text(html, encoding="utf-8")
    out = OUT / f"{name}.png"
    with tempfile.TemporaryDirectory() as profile:
        subprocess.run(
            ["google-chrome", "--headless", "--disable-gpu", "--hide-scrollbars", f"--user-data-dir={profile}",
             f"--force-device-scale-factor={SCALE}", f"--window-size={width},{height}",
             f"--screenshot={out}", src.as_uri()],
            check=True, capture_output=True,
        )
    img = Image.open(out).convert("RGB")
    bbox = ImageChops.difference(img, Image.new("RGB", img.size, "white")).getbbox()
    if bbox:
        pad = 16 * SCALE
        img = img.crop((max(bbox[0] - pad, 0), max(bbox[1] - pad, 0),
                        min(bbox[2] + pad, img.width), min(bbox[3] + pad, img.height)))
    img.save(out)
    print(f"{out.relative_to(ROOT)}  {img.width}x{img.height}")


# ====================================================================================== 1. Componentes y conectores
class Canvas:
    def __init__(self):
        self.divs, self.svg = [], []

    def box(self, x, y, w, h, kind, num, name, tech, sub="", new=False, dashed=False):
        f, c = K[kind]
        style = "dashed" if dashed else "solid"
        tag = '<div style="position:absolute;right:12px;top:-10px"><span class="tag">NUEVO EN EL P4</span></div>' if new else ""
        sub_html = f'<div style="font-size:12.5px;color:#3b4252;margin-top:2px">{sub}</div>' if sub else ""
        self.divs.append(
            f'<div class="abs" style="left:{x}px;top:{y}px;width:{w}px;height:{h}px;background:{f};'
            f'border:2.2px {style} {c};border-radius:7px;display:flex;flex-direction:column;justify-content:center;'
            f'align-items:center;text-align:center;padding:4px 30px">{icon(kind)}{tag}'
            f'<div style="font-size:12px;color:#5b6170">{num}</div>'
            f'<div style="font-size:19px;font-weight:700;margin:1px 0 2px">{name}</div>'
            f'<div style="font-size:13.5px">{tech}</div>{sub_html}</div>')

    def cyl(self, cx, y, w, h, num, name, tech, sub="", new=False):
        f, c = K["db"]
        x, ry = cx - w / 2, 11
        self.svg.append(
            f'<path d="M{x},{y} L{x},{y + h - ry} A{w / 2},{ry} 0 0 0 {x + w},{y + h - ry} L{x + w},{y} Z" '
            f'fill="{f}" stroke="{c}" stroke-width="2.2"/>'
            f'<ellipse cx="{cx}" cy="{y}" rx="{w / 2}" ry="{ry}" fill="{f}" stroke="{c}" stroke-width="2.2"/>')
        tag = '<div><span class="tag">NUEVO EN EL P4</span></div>' if new else ""
        self.divs.append(
            f'<div class="abs" style="left:{x}px;top:{y + 12}px;width:{w}px;height:{h - 22}px;display:flex;'
            f'flex-direction:column;justify-content:center;align-items:center;text-align:center;z-index:3">'
            f'{tag}<div style="font-size:12px;color:#5b6170">{num}</div>'
            f'<div style="font-size:17px;font-weight:700">{name}</div><div style="font-size:13px">{tech}</div>'
            f'<div style="font-size:11.5px;color:#3b4252">{sub}</div></div>')

    def actor(self, x, y, w, h, title, sub, new=False):
        tag = ' <span class="tag" style="background:#fff;color:%s">NUEVO</span>' % NAVY if new else ""
        self.divs.append(
            f'<div class="abs" style="left:{x}px;top:{y}px;width:{w}px;height:{h}px;background:{NAVY};color:#fff;'
            f'border-radius:34px;display:flex;flex-direction:column;justify-content:center;align-items:center;'
            f'text-align:center"><div style="font-size:18px;font-weight:700">{title}{tag}</div>'
            f'<div style="font-size:13px;opacity:.85;margin-top:3px">{sub}</div></div>')

    def port(self, x, y, text):
        self.divs.append(f'<div class="port" style="left:{x}px;top:{y}px">{text}</div>')

    def label(self, x, y, text, color, anchor="left", bold_new=False):
        tr = {"left": "translate(0,-50%)", "right": "translate(-100%,-50%)", "center": "translate(-50%,-50%)"}[anchor]
        style = f"border-color:{color};color:{color};transform:{tr}"
        if bold_new:
            style += f";box-shadow:0 0 0 2px #fff,0 0 0 3.5px {NEW}"
        self.divs.append(f'<div class="lbl" style="left:{x}px;top:{y}px;{style}">{text}</div>')

    def line(self, pts, color, dash=None, arrow=False, width=2.4):
        d = " ".join(f"{'M' if i == 0 else 'L'}{px},{py}" for i, (px, py) in enumerate(pts))
        da = f' stroke-dasharray="{dash}"' if dash else ""
        mk = f' marker-end="url(#a{color[1:]})"' if arrow else ""
        self.svg.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{width}"{da}{mk}/>')

    def ball(self, x, y_edge, color, direction="down"):
        """Bola (interfaz ofrecida) y socket (requerida) sobre el puerto del servidor. Devuelve el extremo del socket."""
        s = -1 if direction == "down" else 1
        cy = y_edge + s * 24
        self.svg.append(
            f'<line x1="{x}" y1="{cy - s * 8}" x2="{x}" y2="{y_edge + s * 9}" stroke="{color}" stroke-width="2.2"/>'
            f'<circle cx="{x}" cy="{cy}" r="8" fill="#fff" stroke="{color}" stroke-width="2.4"/>'
            f'<path d="M{x - 14},{cy} A14,14 0 0 {1 if direction == "down" else 0} {x + 14},{cy}" fill="none" '
            f'stroke="{color}" stroke-width="2.4"/>')
        return cy + s * 14

    def req(self, x, y1, y2, color, pc, ps, text, lx=None, ly=None, anchor="left", new=False, dash=None):
        """Conector de petición-respuesta vertical: cliente en y1 (puerto pc), servidor en y2 (puerto ps)."""
        direction = "down" if y2 > y1 else "up"
        end = self.ball(x, y2, color, direction)
        self.line([(x, y1), (x, end)], color, dash=dash)
        self.port(x, y1, pc)
        self.port(x, y2, ps)
        if text:
            self.label(lx if lx is not None else x + 14, ly if ly is not None else (y1 + y2) / 2, text, color,
                       anchor, bold_new=new)

    def html(self, w, h):
        colors = {C_REST, C_GQL, C_SSE, C_HTTP, C_AMQP, C_DB, NAVY, "#7a8394", "#2e7d32"}
        markers = "".join(
            f'<marker id="a{c[1:]}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="5.5" markerHeight="5.5" '
            f'orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="{c}"/></marker>' for c in colors)
        svg = (f'<svg class="abs" style="left:0;top:0;z-index:2" width="{w}" height="{h}"><defs>{markers}</defs>'
               + "".join(self.svg) + "</svg>")
        return f'<div style="position:relative;width:{w}px;height:{h}px">{"".join(self.divs)}{svg}</div>'


def legend_cc():
    def sw(kind, text):
        f, c = K[kind]
        return f'<div class="it"><div class="sw" style="background:{f};border-color:{c}"></div>{text}</div>'

    def ln(color, text, dash="", end="ball"):
        da = f'stroke-dasharray="{dash}"' if dash else ""
        tip = (f'<circle cx="44" cy="10" r="6" fill="#fff" stroke="{color}" stroke-width="2.2"/>'
               f'<path d="M44,0 A10,10 0 0 0 44,20" fill="none" stroke="{color}" stroke-width="2.2"/>'
               if end == "ball" else f'<path d="M40,3 L52,10 L40,17 z" fill="{color}"/>')
        return (f'<div class="it"><svg width="56" height="20"><line x1="2" y1="10" x2="{36 if end == "ball" else 42}" '
                f'y2="10" stroke="{color}" stroke-width="2.4" {da}/>{tip}</svg>{text}</div>')

    return (
        '<div class="legend" style="margin:26px 25px 0">'
        '<div class="row">' + sw("rp", "Borde (-rp)") + sw("fr", "Presentación (-fr)") + sw("io", "Interoperabilidad (-io)")
        + sw("or", "Orquestación (-or)") + sw("lo", "Lógica (-lo)") + sw("as", "Asincronía (-as)") + sw("db", "Datos (-db)")
        + sw("k8", "Plataforma k3s")
        + '<div class="it"><span class="port" style="position:static;transform:none">pN</span>Puerto</div>'
        + '<div class="it"><span class="tag">NUEVO EN EL P4</span>Elemento o conector nuevo</div></div>'
        '<div class="row">' + ln(C_REST, "REST (JSON)") + ln(C_GQL, "GraphQL") + ln(C_SSE, "SSE (flujo)")
        + ln(C_HTTP, "HTTP · páginas") + ln(C_AMQP, "AMQP · publica", "6 4", "arrow") + ln(C_AMQP, "AMQP · consume", "", "arrow")
        + ln(C_DB, "Conector de base de datos", "6 4", "arrow") + ln(C_DNS, "DNS (c27)", "2 4") + '</div>'
        '<div class="note">Bola: interfaz que ofrece el servidor · socket: la que requiere el cliente. ×N: réplicas del '
        'Deployment (k8s/apps/). Cada conector llega al <b>nombre de un Service</b> de Kubernetes, no a una IP (C2); c25 '
        'usa el Service headless agr-gateway-or-headless para repartir petición por petición (R1). c22–c24 y c28 viajan '
        'con TLS hasta agr-proxy-rp. Todos los componentes consultan a CoreDNS (c27); por claridad solo se dibujan el '
        'proxy y el gateway. Las flechas AMQP apuntan al broker. Las NetworkPolicies (S3) solo permiten los conectores '
        'dibujados.</div></div>')


def vista_cc():
    W, H = 1920, 1810
    v = Canvas()
    # actores
    v.actor(330, 18, 500, 84, "Navegador del votante", "ejecuta el código cliente de agr-web-fr · https://&lt;IP de un nodo&gt;")
    v.actor(900, 18, 330, 84, "Sistema externo", "consume /interop/v1 · HTTPS", new=True)
    v.actor(1500, 18, 300, 84, "Administrador", "terminal · k8s/tools/agora.sh")
    # límite del sistema
    v.divs.append('<div class="abs" style="left:25px;top:142px;width:1870px;height:1645px;border:2px dashed #9aa3b2;'
                  'border-radius:18px;background:#fafbfd;z-index:0"></div>'
                  '<div class="abs" style="left:48px;top:154px;font-size:17px;font-weight:700;color:#3b4252">'
                  'Sistema AGORA · Prototipo 4 · clúster k3s, namespace agora</div>')
    # componentes
    v.box(120, 250, 1340, 100, "rp", "component-17", "agr-proxy-rp ×2",
          "Nginx (Alpine 3.22) · TLS 1.2/1.3 en :443 · :80 solo redirige · least_conn entre las réplicas del gateway (R1)",
          "una réplica por nodo (Hot Spare, C1) · Service LoadBalancer :443 · :80")
    v.box(470, 480, 410, 100, "fr", "component-1", "agr-web-fr ×2", "TypeScript · Next.js (SSR)", "Hot Spare (C1)")
    v.box(960, 480, 290, 100, "io", "component-19", "agr-interop-io ×2", "Python · FastAPI · OpenAPI 3.1 (I1)",
          "adaptador REST · JSON o CSV", new=True)
    v.box(1272, 480, 208, 100, "k8", "component-18", "CoreDNS", "kube-system · :53", "Service Discovery (C2)", new=True)
    v.divs[-1] = v.divs[-1].replace("padding:4px 30px", "padding:4px 4px 4px 34px")
    v.box(1500, 480, 300, 100, "fr", "component-2", "agr-admin-fr", "Go · Cobra (CLI)", "pod bajo demanda (kubectl run)",
          dashed=True)
    v.box(70, 750, 1780, 100, "or", "component-3", "agr-gateway-or ×2",
          "TypeScript · Node.js 22 · API Gateway / BFF · saga del voto · circuit breaker por servicio y reintento de lecturas (C4)",
          "Hot Spare (C1) · el proxy lo encuentra por el Service headless agr-gateway-or-headless (R1)")
    logic = [
        (70, 230, "component-4", "agr-auth-lo ×2", "Java 21 · Spring · S4", "Hot Spare (C1)"),
        (326, 230, "component-5", "agr-voter-lo ×2", "Java 21 · Spring Boot", "Hot Spare (C1)"),
        (582, 420, "component-6", "agr-election-lo ×3", "Python · FastAPI · Strawberry · Cache-Aside (R2)",
         "réplicas tras su Service (R1)"),
        (1028, 230, "component-7", "agr-vote-lo ×2", "Go · outbox", "Hot Spare (C1)"),
        (1284, 260, "component-8", "agr-results-lo ×1", "Rust · axum", "Recreate · un consumidor"),
        (1570, 260, "component-9", "agr-audit-lo ×1", "C# · .NET 10 · HMAC (S5)", "Cold Spare (C1) · Recreate"),
    ]
    for x, w, n, name, tech, sub in logic:
        v.box(x, 1080, w, 100, "lo", n, name, tech, sub)
    dbs = [
        (185, 210, "component-11", "agr-auth-db", "PostgreSQL 16"),
        (441, 210, "component-12", "agr-voters-db", "PostgreSQL 16"),
        (690, 196, "component-13", "agr-elections-db", "PostgreSQL 16"),
        (1082, 160, "component-14", "agr-votes-db", "MongoDB 7"),
        (1340, 180, "component-15", "agr-results-db", "Redis 7"),
        (1640, 180, "component-16", "agr-audit-db", "MongoDB 7"),
    ]
    for cx, w, n, name, tech in dbs:
        v.cyl(cx, 1400, w, 112, n, name, tech, "StatefulSet · PVC")
    v.cyl(900, 1400, 176, 124, "component-20", "agr-cache-db", "Redis 7", "sin disco · caché de R2", new=True)
    f, c = K["as"]
    v.divs.append(
        f'<div class="abs" style="left:1028px;top:1640px;width:822px;height:104px;background:{f};border:2.2px solid {c};'
        f'border-radius:7px">{icon("as")}<div style="position:absolute;left:40px;top:14px;width:330px;text-align:center">'
        f'<div style="font-size:12px;color:#5b6170">component-10</div><div style="font-size:19px;font-weight:700">'
        f'agr-broker-as ×1</div><div style="font-size:13.5px">RabbitMQ 3.13 · StatefulSet · PVC</div></div>'
        f'<div style="position:absolute;left:380px;top:16px;width:420px;text-align:center;font-size:13px">'
        f'<div style="color:{c};font-weight:700;font-size:14.5px">exchange agora.votes (fanout)</div>'
        f'colas results.vote-registered · audit.vote-registered<div style="color:#5b6170">cartas muertas: agora.dlx</div>'
        f'</div></div>')

    # conectores externos → proxy
    v.req(440, 102, 250, C_HTTP, "p47", "p48", "c24 · HTTPS · páginas", lx=426, ly=206, anchor="right")
    v.req(590, 102, 250, C_REST, "p43", "p44", "c22 · REST · HTTPS", lx=604, ly=152)
    v.req(740, 102, 250, C_SSE, "p45", "p46", "c23 · SSE · HTTPS", lx=754, ly=190)
    v.req(1060, 102, 250, C_REST, "p57", "p58", "c28 · REST · HTTPS · /interop/", lx=1074, ly=170, new=True)
    # administrador → CLI
    v.line([(1650, 102), (1650, 470)], "#7a8394", dash="4 5", arrow=True)
    v.label(1664, 300, "kubectl run … agr-admin-fr", "#5b6170")
    # proxy → web, gateway, interop, DNS
    v.req(230, 350, 750, C_REST, "p49", "p50", "c25 · REST + SSE (HTTP) · agr-gateway-or-headless:8080", lx=244, ly=420)
    v.req(620, 350, 480, C_HTTP, "p51", "p52", "c26 · HTTP · agr-web-fr:3000", lx=634, ly=408)
    v.req(1060, 350, 480, C_HTTP, "p59", "p60", "c29 · HTTP · agr-interop-io:8006", lx=1074, ly=408, new=True)
    v.req(1340, 350, 480, C_DNS, "p53", "p54", "c27 · DNS", lx=1354, ly=410, new=True, dash="2 5")
    # presentación → gateway
    v.req(540, 580, 750, C_REST, "p1", "p2", "c1 · REST", lx=554, ly=660)
    v.req(780, 580, 750, C_GQL, "p3", "p4", "c2 · GraphQL", lx=794, ly=660)
    v.req(1100, 580, 750, C_REST, "p61", "p62", "c30 · REST · agr-gateway-or:8080", lx=1114, ly=640, new=True)
    v.req(1650, 580, 750, C_REST, "p7", "p8", "c4 · REST", lx=1664, ly=660)
    v.req(1400, 750, 580, C_DNS, "p55", "p56", "c27 · DNS", lx=1414, ly=690, new=True, dash="2 5")
    # gateway → lógica
    for x, col, pc, ps, t in [
        (185, C_REST, "p9", "p10", "c5 · REST"), (441, C_REST, "p11", "p12", "c6 · REST"),
        (712, C_REST, "p13", "p14", "c7 · REST"), (842, C_GQL, "p15", "p16", "c8 · GraphQL"),
        (1143, C_REST, "p17", "p18", "c9 · REST"), (1370, C_REST, "p19", "p20", "c10 · REST"),
        (1470, C_SSE, "p21", "p22", "c11 · SSE"), (1700, C_REST, "p23", "p24", "c12 · REST"),
    ]:
        v.req(x, 850, 1080, col, pc, ps, t, lx=x + 12, ly=965)
    v.divs = [d.replace('left:1482px;top:965px', 'left:1482px;top:1000px') for d in v.divs]
    # lógica → bases
    for x, pc, ps, t, new in [
        (185, "p31", "p32", "c16 · JDBC (PostgreSQL)", False), (441, "p33", "p34", "c17 · JDBC (PostgreSQL)", False),
        (690, "p35", "p36", "c18 · SQLAlchemy", False), (900, "p63", "p64", "c31 · Redis (RESP)", True),
        (1082, "p37", "p38", "c19 · Driver MongoDB", False), (1340, "p39", "p40", "c20 · Redis (RESP)", False),
        (1640, "p41", "p42", "c21 · Driver MongoDB", False),
    ]:
        v.line([(x, 1180), (x, 1386)], C_DB, dash="6 5", arrow=True)
        v.port(x, 1180, pc)
        v.port(x, 1400, ps)
        v.label(x, 1288, t, C_DB, "center", bold_new=new)
    # AMQP
    for x, pc, ps, t, dash in [(1215, "p25", "p26", "c13 · publica", "7 5"), (1500, "p27", "p28", "c14 · consume", None),
                               (1790, "p29", "p30", "c15 · consume", None)]:
        v.line([(x, 1180), (x, 1626)], C_AMQP, dash=dash, arrow=True)
        v.port(x, 1180, pc)
        v.port(x, 1640, ps)
        v.label(x - 12, 1590, t, C_AMQP, "right")
    body = v.html(W, H) + legend_cc()
    render("p4_cc", page(W, body), W, H + 330)


# ============================================================================================ 2. Despliegue
# Componente de software -> nivel (color) y número de la vista C&C. Las filas siguen este orden.
DEPLOY_ROWS = [
    ("agr-proxy-rp", "rp", "component-17"), ("agr-web-fr", "fr", "component-1"), ("agr-interop-io", "io", "component-19"),
    ("agr-admin-fr", "fr", "component-2"), ("agr-gateway-or", "or", "component-3"), ("agr-auth-lo", "lo", "component-4"),
    ("agr-voter-lo", "lo", "component-5"), ("agr-election-lo", "lo", "component-6"), ("agr-vote-lo", "lo", "component-7"),
    ("agr-results-lo", "lo", "component-8"), ("agr-audit-lo", "lo", "component-9"), ("agr-broker-as", "as", "component-10"),
    ("agr-auth-db", "db", "component-11"), ("agr-voters-db", "db", "component-12"), ("agr-elections-db", "db", "component-13"),
    ("agr-votes-db", "db", "component-14"), ("agr-results-db", "db", "component-15"), ("agr-audit-db", "db", "component-16"),
    ("agr-cache-db", "db", "component-20"),
]
SYS_ROWS = [("coredns", "CoreDNS", "component-18"), ("svclb-agr-proxy-rp", "ServiceLB de k3s", "")]
NEW_P4 = {"agr-interop-io", "agr-cache-db", "coredns"}
# S3 · Network Segmentation: cada componente queda en una zona; las NetworkPolicies de k8s/policies/ (default-deny más
# una por componente) solo abren los flujos F1–F25 entre zonas. Equivalen a las redes de Docker del P3.
ZONES = [
    ("borde", ["agr-proxy-rp"], "Zona de borde", "P3: agr-public-net",
     "entra: cualquier origen a :443/:80 (F1, F2) · sale: solo a web, adaptador y gateway (F21–F23)"),
    ("presentacion", ["agr-web-fr", "agr-interop-io", "agr-admin-fr"], "Zona de presentación", "P3: agr-edge-net",
     "entra: solo desde el proxy (F21, F23) · sale: solo al gateway (F3, F4, F24)"),
    ("orquestacion", ["agr-gateway-or"], "Zona de orquestación", "P3: agr-edge-net + agr-back-net",
     "entra: proxy, web, CLI y adaptador (F22, F3, F4, F24) · sale: solo a los servicios (F5–F10)"),
    ("logica", ["agr-auth-lo", "agr-voter-lo", "agr-election-lo", "agr-vote-lo", "agr-results-lo", "agr-audit-lo"],
     "Zona de lógica", "P3: agr-back-net",
     "entra: solo el gateway (F5–F10) · sale: a su base, al broker o a la caché (F11–F19, F25) · ningún servicio ve a otro"),
    ("bus", ["agr-broker-as"], "Zona de mensajería", "P3: agr-bus-net",
     "entra: solo agr-vote-lo, agr-results-lo y agr-audit-lo (F17–F19) · sin salida"),
    ("datos", ["agr-auth-db", "agr-voters-db", "agr-elections-db", "agr-votes-db", "agr-results-db", "agr-audit-db",
               "agr-cache-db"], "Zona de datos", "P3: una agr-<x>-data-net por servicio",
     "entra: solo el servicio dueño de cada base (F11–F16, F25) · sin salida · ninguna base ve a otra"),
]
ZONE_OF = {k: z for z in ZONES for k in z[1]}
SNAP = ROOT / "p4" / "diagramas"


def _pods():
    """Pods del snapshot (kubectl get pods -o json) agrupados por componente y nodo."""
    import json
    out = {}
    for ns in ("agora", "kube-system"):
        for it in json.loads((SNAP / f"pods_{ns}.json").read_text())["items"]:
            meta, spec = it["metadata"], it["spec"]
            app = meta.get("labels", {}).get("app") or meta.get("labels", {}).get("k8s-app", "")
            name = meta["name"]
            key = next((k for k, *_ in DEPLOY_ROWS + SYS_ROWS if name.startswith(k)), None)
            if key is None and app == "kube-dns":
                key = "coredns"
            if key is None:
                continue
            owner = (meta.get("ownerReferences") or [{}])[0].get("kind", "")
            pvcs = [v["persistentVolumeClaim"]["claimName"] for v in spec.get("volumes", []) if "persistentVolumeClaim" in v]
            conts = [(c["name"], c["image"], [str(p["containerPort"]) for p in c.get("ports", [])], True)
                     for c in spec.get("initContainers", [])]
            conts += [(c["name"], c["image"], [str(p["containerPort"]) for p in c.get("ports", [])], False)
                      for c in spec["containers"]]
            out.setdefault(key, {}).setdefault(spec.get("nodeName"), []).append(
                {"name": name, "ip": it.get("status", {}).get("podIP", ""), "owner": owner, "pvcs": pvcs, "conts": conts})
    return out


def vista_despliegue():
    pods = _pods()
    nodes = __import__("json").loads((SNAP / "nodos.json").read_text())["items"]
    info = {n["metadata"]["name"]: n["status"]["nodeInfo"] | {"cpu": n["status"]["capacity"]["cpu"],
            "ip": n["status"]["addresses"][0]["address"]} for n in nodes}
    fecha = (SNAP / "snapshot_fecha.txt").read_text().strip()[:16].replace("T", " ")
    W = 1770
    NX = {"agora-control": 20, "agora-worker": 1060}
    NW, MX, MW = 690, 760, 250
    PX, PW = 28 + 12, NW - 56 - 24          # contenedor: borde del nodo + entorno + pod
    v = Canvas()
    green = "#2e7d32"

    def cont_h(c):
        return 46

    def pod_h(p):
        return 28 + sum(cont_h(c) + 6 for c in p["conts"])

    def draw_pod(x, y, p, kind, dashed=False):
        h = pod_h(p)
        style = "dashed" if dashed else "solid"
        v.divs.append(
            f'<div class="abs" style="left:{x}px;top:{y}px;width:{NW - 56}px;height:{h}px;border:2px {style} #384152;'
            f'border-radius:9px;background:#fff;z-index:1"><div style="position:absolute;left:10px;top:6px;font-size:12.5px">'
            f'<span style="color:#5b6170">«pod»</span> <b>{escape(p["name"])}</b></div>'
            f'<div style="position:absolute;right:8px;top:4px;font-size:12px;color:#5b6170">'
            + "".join(f'<span class="pvc">PVC {escape(pvc)} · 2 GiB</span> ' for pvc in p["pvcs"])
            + f'{p["ip"] or escape(p["owner"])}</div></div>')
        cy, centers = y + 27, []
        f, c = K[kind]
        for name, image, ports, init in p["conts"]:
            ch = cont_h(None)
            img = image.replace("ghcr.io/cam152/arquisoft/", "ghcr.io/…/")
            bstyle = "dashed" if init or dashed else "solid"
            label = "«contenedor de inicio»" if init else "«contenedor»"
            port = f'<span class="tcp">tcp {" · ".join(ports)}</span>' if ports else ('<span class="tcp">se ejecuta y termina</span>' if init else "")
            v.divs.append(
                f'<div class="abs cont" style="left:{x + 12}px;top:{cy}px;width:{NW - 80}px;height:{ch}px;'
                f'background:{f if not init else "#fff"};border:1.8px {bstyle} {c};border-left:7px solid {c}">'
                f'<div><span class="st">{label}</span> <b>{escape(name)}</b><div class="img">{escape(img)}</div></div>{port}</div>')
            if not init:
                centers.append((x + 12, x + 12 + NW - 80, cy + ch / 2))
            cy += ch + 6
        return h, centers

    css = f"""
    .cont {{ border-radius: 6px; display: flex; justify-content: space-between; align-items: center; padding: 2px 10px;
             z-index: 2; font-size: 15px; }}
    .cont .st {{ font-size: 11.5px; color: #4a5263; }}
    .cont .img {{ font-size: 12.5px; color: #2d3340; font-family: {MONO}; }}
    .tcp {{ border: 1.4px solid #9aa3b2; border-radius: 5px; font-size: 11.5px; font-weight: 700; padding: 1px 7px;
            white-space: nowrap; background: #fff; }}
    .pvc {{ border: 1.4px solid {K["db"][1]}; border-radius: 10px; padding: 0 8px; background: #fff7ee; color: #7a4206;
            font-weight: 700; }}
    .zone {{ z-index: 4; font-size: 11px; line-height: 1.25; color: #5a1f1a; text-align: center; background: #fff6f5;
             border: 1.6px solid #b3261e; border-radius: 7px; padding: 2px 6px; }}
    .zone b {{ color: #b3261e; font-size: 12.5px; }}
    .pub {{ position: absolute; background: #d79a00; color: #fff; font-weight: 700; font-size: 12.5px; border-radius: 4px;
            padding: 2px 8px; transform: translate(-50%, -50%); z-index: 6; }}
    """
    # ---- filas
    y = 296
    arrows = []
    rows = [(k, kind, num, k) for k, kind, num in DEPLOY_ROWS] + [None] + [(k, "k8", num, label) for k, label, num in SYS_ROWS]
    sys_y = None
    zone_marks = []
    for row in rows:
        if row is None:
            sys_y = y
            y += 44
            continue
        key, kind, num, label = row
        z = ZONE_OF.get(key)
        if z and z[1][0] == key:      # primera fila de la zona: encabezado que cruza los dos nodos
            zone_marks.append((y, z))
            y += 60
        heights, cents = [], []
        for node, x0 in NX.items():
            yy = y
            plist = sorted(pods.get(key, {}).get(node, []), key=lambda p: p["name"])
            if key == "agr-admin-fr" and node == "agora-control":
                plist = [{"name": "agr-admin-fr (bajo demanda)", "ip": "", "owner": "kubectl run · k8s/tools/agora.sh",
                          "pvcs": [], "conts": [("agr-admin-fr", "ghcr.io/cam152/arquisoft/agr-admin-fr", [], False)]}]
            for p in plist:
                h, cs = draw_pod(x0 + 28, yy, p, kind, dashed=key == "agr-admin-fr")
                cents += [(node, c) for c in cs]
                yy += h + 6
            heights.append(yy - y - 6)
        rh = max(heights + [68])
        # componente (elemento de software) en la columna del centro
        f, c = K[kind]
        cy = y + rh / 2 - 4
        tag = '<div style="position:absolute;right:6px;top:-9px"><span class="tag">NUEVO</span></div>' if key in NEW_P4 else ""
        ctl = {"agr-admin-fr": "pod bajo demanda"}.get(key, "")
        reps = sum(len(pods.get(key, {}).get(n, [])) for n in NX)
        if not ctl and reps:
            owner = next(p["owner"] for n in NX for p in pods.get(key, {}).get(n, []))
            ctl = {"ReplicaSet": "Deployment", "StatefulSet": "StatefulSet", "DaemonSet": "DaemonSet"}.get(owner, owner) + f" · {reps} pod{'s' if reps > 1 else ''}"
        v.divs.append(
            f'<div class="abs" style="left:{MX}px;top:{cy - 33}px;width:{MW}px;height:66px;background:{f};border:2.2px solid {c};'
            f'border-radius:7px;display:flex;flex-direction:column;justify-content:center;align-items:center;z-index:3">'
            f'{icon(kind)}{tag}<div style="font-size:11px;color:#5b6170">{num or "plataforma k3s"}</div>'
            f'<div style="font-size:15.5px;font-weight:700">{escape(label)}</div><div style="font-size:11.5px">{ctl}</div></div>')
        for node, (xl, xr, ccy) in cents:
            if node == "agora-control":
                arrows.append([(MX, cy), (MX - 22, cy), (xr + 26, ccy), (xr + 3, ccy)])
            else:
                arrows.append([(MX + MW, cy), (MX + MW + 22, cy), (xl - 26, ccy), (xl - 3, ccy)])
        y += rh + 10
    bottom = y + 6
    ZC = "#b3261e"
    for i, (zy, z) in enumerate(zone_marks):
        end = zone_marks[i + 1][0] - 8 if i + 1 < len(zone_marks) else sys_y - 4
        # franja de la zona en la columna central y separadores dentro de cada nodo
        v.divs.append(f'<div class="abs" style="left:{MX - 30}px;top:{zy + 4}px;width:{MW + 60}px;height:{end - zy - 4}px;'
                      f'border:1.6px dashed {ZC};border-radius:8px;background:#fff6f5;z-index:0"></div>')
        for node, x0 in NX.items():
            v.divs.append(f'<div class="abs" style="left:{x0 + 28}px;top:{zy + 14}px;width:{NW - 56}px;'
                          f'border-top:1.6px dashed {ZC};z-index:1"></div>'
                          f'<div class="abs" style="left:{x0 + 40}px;top:{zy + 4}px;background:#f4f5f8;padding:0 6px;'
                          f'font-size:12.5px;font-weight:700;color:{ZC};z-index:2">{z[2].lower()}</div>')
        v.divs.append(f'<div class="abs zone" style="left:{MX - 30}px;top:{zy - 2}px;width:{MW + 60}px">'
                      f'<b>{z[2]}</b> <span style="color:#7a4a46">· {escape(z[3])}</span><div>{escape(z[4])}</div></div>')
    for pts in arrows:
        v.line(pts, green, dash="5 4", arrow=True, width=1.8)
    # ---- nodos y entornos de ejecución (detrás de los pods)
    for node, x0 in NX.items():
        i = info[node]
        role = "servidor k3s (control-plane)" if node == "agora-control" else "agente k3s"
        hw = "Intel i7-9750H · 15 GiB" if node == "agora-control" else "Intel i7-4510U · 11 GiB"
        extra = " · etiqueta agora-data=true · aquí corre k6" if node == "agora-control" else ""
        v.divs.insert(0,
            f'<div class="abs" style="left:{x0}px;top:150px;width:{NW}px;height:{bottom - 150}px;border:2.4px solid #384152;'
            f'border-radius:12px;background:#f4f5f8;box-shadow:7px 7px 0 #e1e4ea">'
            f'<div style="position:absolute;left:16px;top:14px;font-size:18px;font-weight:700">«nodo» {node} '
            f'<span style="font-weight:400;font-size:15px">· {role}</span></div>'
            f'<div style="position:absolute;left:16px;top:42px;font-size:13px;color:#3b4252">{hw} · {i["cpu"]} hilos · '
            f'{escape(i["osImage"])} · {i["ip"]}{extra}</div>'
            f'<div style="position:absolute;left:14px;top:76px;right:14px;bottom:14px;border:1.8px dashed #8c95a6;border-radius:9px">'
            f'<div style="position:absolute;left:12px;top:8px;font-size:13.5px;font-weight:700;color:#3b4252">«entorno de ejecución» '
            f'k3s {escape(i["kubeletVersion"])} · {escape(i["containerRuntimeVersion"])} · namespace agora</div>'
            f'<div style="position:absolute;left:12px;top:30px;font-size:12px;color:#4a5263">'
            f'{"Deployments repartidos entre los dos nodos · StatefulSets fijos aquí (nodeSelector agora-data=true)" if node == "agora-control" else "Deployments sin estado repartidos entre los dos nodos (anti-afinidad)"}'
            f'</div></div>'
            f'<div style="position:absolute;left:28px;top:{sys_y - 150}px;font-size:13.5px;font-weight:700;color:#3b4252">'
            f'namespace kube-system (lo instala k3s)</div></div>')
    # ---- puertos publicados y actores
    for x, t in [(150, ":6443 API"), (560, ":443"), (626, ":80"), (1400, ":443"), (1466, ":80")]:
        v.divs.append(f'<div class="pub" style="left:{x}px;top:150px">{t}</div>')
    v.actor(40, 14, 220, 76, "Administrador", "kubectl · k8s/tools/agora.sh")
    v.actor(330, 14, 260, 76, "Navegador del votante", "HTTPS")
    v.actor(640, 14, 250, 76, "Sistema externo", "HTTPS · /interop/v1", new=True)
    v.line([(150, 90), (150, 136)], NAVY, arrow=True)
    v.line([(460, 90), (460, 118), (1400, 118), (1400, 136)], NAVY, arrow=True)
    v.line([(560, 118), (560, 136)], NAVY, arrow=True)
    v.line([(765, 90), (765, 118)], NAVY)
    v.label(905, 103, "HTTPS → :443 de cualquiera de los dos nodos (Service LoadBalancer · ServiceLB · externalTrafficPolicy: Local)", NAVY)
    # ---- red del clúster y leyenda
    v.divs.append(
        f'<div class="abs" style="left:20px;top:{bottom + 22}px;width:{W - 40}px;border:2px solid {C_HTTP};border-radius:9px;'
        f'background:#eaf6f8;padding:9px 14px;font-size:13px;line-height:1.5"><b style="color:{C_HTTP}">Red del clúster</b> '
        f'(flannel VXLAN entre los dos equipos, red Wi-Fi 192.168.100.0/24; pods 10.42.0.0/24 en agora-control y 10.42.1.0/24 en '
        f'agora-worker) · <b style="color:{C_HTTP}">Services</b>: LoadBalancer agr-proxy-rp (443, 80) · ClusterIP de cada componente '
        f'sin estado · headless agr-gateway-or-headless (R1) y de cada base. Los contenedores se llaman por el nombre del Service '
        f'(CoreDNS, C2), sin importar en qué nodo quedó cada pod.<br><b style="color:#b3261e">Segmentación de red (S3)</b>: la red '
        f'de pods es plana, así que las zonas las imponen 22 NetworkPolicies de k8s/policies/: <b>default-deny</b> de entrada y '
        f'salida para todo el namespace agora, <b>allow-dns</b> hacia CoreDNS y una política por componente (selector app=…) que '
        f'abre cada flujo F1–F25 en la salida del origen y en la entrada del destino. Se aplican en cada pod, sin importar el '
        f'nodo: medido en este clúster, 22 flujos permitidos abiertos, 0 caminos no autorizados y 0 pods de AGORA con salida a '
        f'internet (p4/seguridad/s3/matriz_cluster_2nodos.txt).</div>')
    H = bottom + 150
    legend = (
        '<div class="legend" style="margin:0 20px"><div style="font-weight:700;margin-bottom:6px">Convenciones</div><div class="row">'
        '<div class="it"><div class="sw" style="border-color:#384152;background:#f4f5f8"></div>Nodo (equipo físico)</div>'
        '<div class="it"><div class="sw" style="border-style:dashed;border-color:#8c95a6"></div>Entorno de ejecución (k3s + containerd)</div>'
        '<div class="it"><div class="sw" style="border-color:#384152"></div>Pod (borde punteado: bajo demanda)</div>'
        '<div class="it"><div class="sw" style="border-color:#2e8b57;border-left:7px solid #2e8b57;background:#e0f2e6"></div>Contenedor (punteado: de inicio)</div>'
        f'<div class="it"><span class="tcp">tcp N</span>Puerto del contenedor</div>'
        '<div class="it"><span style="background:#d79a00;color:#fff;font-weight:700;font-size:12px;border-radius:4px;padding:2px 8px">:N</span>Puerto publicado en el nodo</div>'
        f'<div class="it"><span class="pvc" style="font-size:12px">PVC</span>Volumen persistente del pod (local-path)</div>'
        f'<div class="it"><svg width="46" height="12"><line x1="0" y1="6" x2="36" y2="6" stroke="{green}" stroke-width="1.8" stroke-dasharray="5 4"/>'
        f'<path d="M34,1 L44,6 L34,11 z" fill="{green}"/></svg>deployed_in: el componente corre en ese contenedor</div>'
        '<div class="it"><div class="sw" style="border:1.6px dashed #b3261e;background:#fff6f5"></div>Zona de red (S3): NetworkPolicies</div>'
        '<div class="it"><span class="tag">NUEVO</span>Nuevo en el P4</div></div>'
        f'<div class="note">Elementos de software (centro): los componentes de la vista C&C, con el color de su nivel. Fuente: '
        f'kubectl get pods -o json del clúster en funcionamiento ({fecha}, p4/diagramas/pods_*.json) y k8s/. Los pods sin estado '
        f'no tienen nodo fijo: el planificador los reparte y, si un nodo cae, los vuelve a crear en el otro (C3). Imágenes: '
        f'ghcr.io/cam152/arquisoft/&lt;componente&gt;, etiqueta p4-maicol en esta corrida.</div></div>')
    body = v.html(W, H) + legend
    render("p4_despliegue", page(W, body, css), W, H + 260)


# ============================================================================================ 3. Capas
def tier(code, name, kind, zone, inner, side="left"):
    f, c = K[kind]
    badge = (f'<div class="tb" style="background:{c}"><div style="font-size:30px;font-weight:700">{code}</div>'
             f'<div style="font-size:13px">{name}</div></div>')
    return (f'<div class="tier">{badge if side == "left" else ""}<div class="tbox" style="background:{f};border-color:{c}">'
            f'<div class="th"><span style="color:{c}">{name.upper()}</span><span style="color:{c}">{zone}</span></div>'
            f'{inner}</div>{badge if side == "right" else ""}</div>')


def style_box(kind, title, comp, layers, new=False, flex=1):
    f, c = K[kind]
    tag = ' <span class="tag" style="background:#fff;color:%s">NUEVO EN EL P4</span>' % c if new else ""
    cells = []
    for i, (t, mods, nw) in enumerate(layers):
        if i:
            cells.append(f'<div class="arr" style="color:{c}">- -›</div>')
        mark = f' style="border-color:{NEW};box-shadow:inset 0 0 0 1.5px {NEW}"' if nw else f' style="border-color:{c}"'
        cells.append(f'<div class="cell"{mark}><div class="ct">{t}</div><div class="cm">{mods}</div></div>')
    return (f'<div class="sbox" style="border-color:{c};flex:{flex}"><div class="sh" style="background:{c}">'
            f'<div>{title}{tag}</div><div class="sc">{comp}</div></div><div class="cells">{"".join(cells)}</div></div>')


def vista_capas():
    css = f"""
    .tier {{ display: flex; gap: 18px; align-items: stretch; }}
    .tb {{ width: 104px; border-radius: 12px; color: #fff; display: flex; flex-direction: column; justify-content: center;
           align-items: center; flex: none; }}
    .tbox {{ flex: 1; border: 2.4px solid; border-radius: 14px; padding: 10px 18px 16px; }}
    .th {{ display: flex; justify-content: space-between; font-weight: 700; font-size: 16px; margin-bottom: 10px; }}
    .th span:last-child {{ font-size: 13.5px; }}
    .row2 {{ display: flex; gap: 18px; }}
    .sbox {{ border: 2.2px solid; border-radius: 9px; background: #fff; overflow: hidden; margin-top: 8px; }}
    .sh {{ color: #fff; text-align: center; font-weight: 700; font-size: 16px; padding: 7px 8px; }}
    .sh .sc {{ font-weight: 400; font-size: 12.5px; opacity: .95; }}
    .cells {{ display: flex; align-items: stretch; gap: 0; padding: 12px 14px; }}
    .cell {{ flex: 1; border: 1.8px solid; border-radius: 6px; padding: 8px 10px; text-align: center; }}
    .ct {{ font-weight: 700; font-size: 15px; margin-bottom: 4px; }}
    .cm {{ font-family: {MONO}; font-size: 12.5px; line-height: 1.45; color: #2d3340; }}
    .arr {{ align-self: center; padding: 0 6px; font-weight: 700; }}
    .use {{ display: flex; align-items: center; gap: 10px; height: 54px; color: {NAVY}; font-size: 13.5px; font-weight: 700; }}
    .use .pill {{ border: 1.8px solid {NAVY}; border-radius: 12px; padding: 1px 12px; }}
    .use svg {{ flex: none; }}
    .cyls {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px 14px; }}
    .cy {{ position: relative; border: 2px solid {K["db"][1]}; border-top: none; border-radius: 0 0 50% 50% / 0 0 14px 14px;
           background: #fff; text-align: center; padding: 16px 4px 10px; margin-top: 10px; font-size: 15px; font-weight: 700; }}
    .cy::before {{ content: ""; position: absolute; left: -2px; right: -2px; top: -10px; height: 20px; border: 2px solid {K["db"][1]};
                   border-radius: 50%; background: #fff; }}
    .cy small {{ display: block; font-weight: 400; color: #5b6170; font-size: 12.5px; }}
    """

    def use(margin, extra=""):
        return (f'<div class="use" style="margin-left:{margin}px"><svg width="20" height="44"><line x1="10" y1="0" x2="10" y2="32" '
                f'stroke="{NAVY}" stroke-width="2.4" stroke-dasharray="6 4"/><path d="M2,30 L10,44 L18,30 z" fill="{NAVY}"/></svg>'
                f'<span class="pill">allowed to use</span><span>{extra}</span></div>')

    t0 = tier("T0", "Borde", "rp", "NetworkPolicy agr-proxy-rp: entra F1–F2 · sale F21–F23",
              style_box("rp", "Pipeline de Nginx por location · Reverse Proxy + Load Balancer", "agr-proxy-rp ×2", [
                  ("Entrada", "server :443 (TLS 1.2/1.3)<br>certificado del Secret<br>server :80 → 301", False),
                  ("Filtros", "encabezados · HSTS<br>límite 1 MB · limit_req<br>405 en JSON (7.6)", True),
                  ("Enrutamiento", "location / · /api/<br>/interop/ 10 r/s (7.7)<br>SSE sin buffer", True),
                  ("Destinos", "upstream agr_gateway<br>least_conn · resolve (R1)<br>agr_web · agr_interop", True),
              ]))
    t1 = tier("T1", "Presentación", "fr", "salen F3 (web), F4 (CLI) y F24 (interop) → agr-gateway-or",
              '<div class="row2">'
              + style_box("fr", "Next.js App Router · SSR", "agr-web-fr ×2", [
                  ("Interfaz", "app/ (páginas)<br>components/", False),
                  ("Lógica de cliente", "lib/api/server.ts<br>lib/session.ts<br>useResultsStream.ts", False)], flex=1.25)
              + style_box("io", "Adapter · API REST para sistemas externos", "agr-interop-io ×2", [
                  ("Entrada", "main.py<br>X-Interop-Key", True),
                  ("Traducción", "formats.py<br>JSON · CSV · RFC 9457", True),
                  ("Cliente", "gateway.py<br>(httpx)", True)], new=True, flex=1.35)
              + style_box("fr", "CLI por comandos", "agr-admin-fr", [
                  ("Comandos", "internal/commands/", False), ("Cliente HTTP", "internal/client/", False)], flex=0.9)
              + "</div>")
    t2 = tier("T2", "Orquestación", "or", "salen F5–F10 → servicios de lógica",
              style_box("or", "Layered · API Gateway / BFF · sin estado (Hot Spare, C1)", "agr-gateway-or ×2", [
                  ("Entrada", "server.ts · app.ts<br>routes/ · middleware/", False),
                  ("Aplicación", "saga/vote.ts<br>compose/results.ts · sse/", False),
                  ("Integración", "clients/ · upstream.ts<br>resilience/breaker.ts (C4)", True),
              ]))
    t3 = tier("T3", "Lógica", "lo", "cada servicio sale solo a su base (F11–F16), al broker (F17–F19) y a la caché (F25)",
              style_box("lo", "Layered · Controller → Service → Repository", "agr-auth-lo ×2 · agr-voter-lo ×2 · agr-election-lo ×3", [
                  ("Controlador (API)", "AuthController · VoterController<br>routers/elections.py<br>graphql_api.py", False),
                  ("Servicio (reglas)", "AuthService (bloqueo S4)<br>VoterService · services.py", False),
                  ("Repositorio y modelo", "VoterAuthRepository · BallotRepository<br>models.py · database.py<br>cache.py (Cache-Aside, R2)", True),
              ])
              + '<div class="row2">'
              + style_box("lo", "Layered + publicación de eventos", "agr-vote-lo ×2", [
                  ("Handler", "internal/handler/", False), ("Servicio", "internal/service/", False),
                  ("Persistencia y salida", "repository/ · publisher/<br>outbox/", False)])
              + style_box("lo", "Layered event-driven (HTTP + AMQP)", "agr-results-lo ×1 · agr-audit-lo ×1", [
                  ("Entrada", "handler.rs · consumer.rs<br>Controllers/ · Consumers/", False),
                  ("Servicio", "service.rs · hub.rs<br>HashChain (S5)", False),
                  ("Repositorio", "repository.rs (Redis)<br>Repositories/ (MongoDB)", False)])
              + "</div>")
    f_as, c_as = K["as"]
    f_db, c_db = K["db"]
    cyls = "".join(
        f'<div class="cy"{" style=%sborder-color:%s%s" % (chr(34), NEW, chr(34)) if n else ""}>{name}'
        f'{" <span class=tag>NUEVO</span>" if n else ""}<small>{tech}</small></div>'
        for name, tech, n in [("agr-auth-db", "PostgreSQL", False), ("agr-voters-db", "PostgreSQL", False),
                              ("agr-elections-db", "PostgreSQL", False), ("agr-cache-db", "Redis · sin disco (R2)", True),
                              ("agr-votes-db", "MongoDB", False), ("agr-results-db", "Redis", False),
                              ("agr-audit-db", "MongoDB", False)])
    t4 = (f'<div class="tier"><div class="tb" style="background:{c_as}"><div style="font-size:30px;font-weight:700">T4a</div>'
          f'<div style="font-size:13px">Asincronía</div></div>'
          f'<div class="tbox" style="background:{f_as};border-color:{c_as};flex:0.8"><div class="th"><span style="color:{c_as}">'
          f'COMUNICACIÓN ASÍNCRONA</span><span style="color:{c_as}">entra F17–F19</span></div>'
          f'<div style="background:#fff;border:2px solid {c_as};border-radius:9px;padding:14px;text-align:center;font-size:13.5px;line-height:1.6">'
          f'<div style="font-weight:700;font-size:17px">agr-broker-as · RabbitMQ 3.13 · StatefulSet</div>'
          f'<b>exchange agora.votes (fanout)</b><br>colas quorum results.vote-registered y audit.vote-registered<br>'
          f'cartas muertas agora.dlx → results.dead · audit.dead<br>productor: agr-vote-lo · consumidores: results y audit</div></div>'
          f'<div class="tbox" style="background:{f_db};border-color:{c_db};flex:1.25"><div class="th"><span style="color:{c_db}">'
          f'DATOS · una base por servicio</span><span style="color:{c_db}">cada base acepta solo a su servicio</span></div>'
          f'<div class="cyls">{cyls}</div></div>'
          f'<div class="tb" style="background:{c_db}"><div style="font-size:30px;font-weight:700">T4b</div>'
          f'<div style="font-size:13px">Datos</div></div></div>')
    f8, c8 = K["k8"]
    side = (f'<div style="position:absolute;right:0;top:0;bottom:0;width:62px;background:{f8};border:2.2px solid {c8};'
            f'border-radius:12px;display:flex;align-items:center;justify-content:center">'
            f'<div style="writing-mode:vertical-rl;transform:rotate(180deg);font-size:14.5px;font-weight:700;color:{c8};'
            f'white-space:nowrap">PLATAFORMA k3s (transversal) · CoreDNS (C2) · Services y kube-proxy (R1) · '
            f'NetworkPolicies (S3) · probes y reemplazo de pods (C1, C3) <span class="tag">NUEVO EN EL P4</span></div></div>')
    body = (f'<div style="padding:10px 20px"><div style="position:relative;padding-right:84px">{side}'
            + t0 + use(560, "/ → agr-web-fr · /interop/ → agr-interop-io · /api/ → agr-gateway-or (excepción acotada, como en el P3)")
            + t1 + use(760) + t2 + use(760) + t3
            + '<div style="display:flex;justify-content:space-around;padding:0 200px 0 120px">' + use(0) + use(0) + '</div>'
            + t4 + '</div>'
            f'<div class="legend" style="margin-top:22px"><div style="font-weight:700;margin-bottom:6px">Convenciones</div>'
            f'<div class="row"><div class="it"><div class="sw" style="background:#e0f2e6;border-color:#2e8b57;border-left:10px solid #2e8b57"></div>'
            f'Nivel (tier): franja con su código</div><div class="it"><div class="sw" style="border-color:#2e8b57"></div>'
            f'Estilo interno de los componentes</div><div class="it"><div class="sw" style="border-color:#2e8b57;width:44px"></div>'
            f'Capa interna (con sus módulos)</div><div class="it"><div class="sw" style="border-color:{NEW};box-shadow:inset 0 0 0 1.5px {NEW}"></div>'
            f'Capa interna que cambia en el P4</div><div class="it"><span style="color:#2e8b57;font-weight:700">- -›</span>'
            f'Usa a la capa interna siguiente</div></div>'
            f'<div class="note">allowed to use: cada nivel usa solo al inmediatamente inferior (T3 usa T4a y T4b). Excepción '
            f'acotada: T0 usa T1 (/ y /interop/) y T2 (/api/). Las NetworkPolicies (S3) hacen cumplir la regla en el clúster: '
            f'default-deny y solo los flujos F1–F25. La plataforma k3s es transversal: la usan todos los niveles y no usa a '
            f'ninguno.</div></div></div>')
    render("p4_capas", page(1940, body, css), 1940, 2700)


# ============================================================================================ 4. Descomposición
MODULES = [
    ("(1) Autenticación", "agr-auth-lo", False, [
        ("1.1 Iniciar sesión con documento y clave", 0), ("1.2 Emitir token JWT (vence en 1 hora)", 0),
        ("1.3 Validar token JWT", 0), ("1.4 Contar intentos fallidos (S4)", 0), ("1.5 Bloquear la cuenta 15 min al 5.º fallo (S4)", 0)]),
    ("(2) Gestión de elecciones", "agr-election-lo", False, [
        ("(2.1) Elecciones", [("2.1.1 Crear elección en borrador", 0), ("2.1.2 Editar elección (solo borrador)", 0),
                              ("2.1.3 Eliminar elección (solo borrador)", 0), ("2.1.4 Listar y consultar elecciones", 0),
                              ("2.1.5 Abrir elección (mínimo 2 candidatos)", 0), ("2.1.6 Cerrar elección", 0)], False),
        ("(2.2) Candidatos", [("2.2.1 Agregar candidato (solo borrador)", 0), ("2.2.2 Quitar candidato (solo borrador)", 0),
                              ("2.2.3 Consultar candidato", 0)], False)]),
    ("(3) Participación", "agr-voter-lo", False, [
        ("3.1 Marcar participación (una por elección)", 0), ("3.2 Rechazar un segundo voto (409)", 0),
        ("3.3 Desmarcar participación (compensación)", 0)]),
    ("(4) Votación", "agr-gateway-or · agr-vote-lo", False, [
        ("4.1 Emitir voto (saga orquestada)", 0), ("4.2 Guardar voto anónimo", 0),
        ("4.3 Evitar duplicados (Idempotency-Key)", 0), ("4.4 Publicar VoteRegistered (outbox)", 0)]),
    ("(5) Resultados", "agr-results-lo · agr-gateway-or", False, [
        ("5.1 Contar votos por candidato", 0), ("5.2 Ignorar eventos repetidos", 0), ("5.3 Consultar resultados", 0),
        ("5.4 Transmitir resultados en vivo (SSE)", 0)]),
    ("(6) Auditoría", "agr-audit-lo · agr-gateway-or · agr-admin-fr", False, [
        ("(6.1) Registro", [("6.1.1 Registrar cada evento de voto", 0), ("6.1.2 Encadenar el evento con HMAC-SHA256 (S5)", 0),
                            ("6.1.3 Encadenar eventos previos al iniciar (S5)", 0), ("6.1.4 Consultar eventos de auditoría", 0)], False),
        ("(6.2) Verificación de integridad", [("6.2.1 Verificar la cadena y señalar el evento alterado (agora audit verify, S5)", 0)], False)]),
    ("(7) Acceso seguro", "agr-proxy-rp", False, [
        ("7.1 Cifrar el canal: HTTPS con TLS 1.2/1.3, 80 → 301 y HSTS (S1)", 0),
        ("7.2 Enrutar / a la web y /api/ al gateway; SSE sin buffer (S2)", 0),
        ("7.3 Proteger la entrada: máx. 1 MB y encabezados de seguridad (S2)", 0),
        ("7.4 Limitar los intentos de login por IP (429, S4)", 0),
        ("7.5 Repartir cada petición entre las réplicas del gateway (least_conn, R1)", 2),
        ("7.6 Rechazar métodos no admitidos con 405 sin revelar la tecnología", 1),
        ("7.7 Enrutar /interop/ y limitarlo a 10 peticiones/s por IP", 1)]),
    ("(8) Interoperabilidad", "agr-interop-io", True, [
        ("(8.1) Contrato", [("8.1.1 Publicar el contrato OpenAPI 3.1", 1)], True),
        ("(8.2) Consulta para sistemas externos", [("8.2.1 Autenticar al sistema externo (X-Interop-Key)", 1),
                                                   ("8.2.2 Listar elecciones", 1), ("8.2.3 Consultar una elección", 1),
                                                   ("8.2.4 Consultar resultados en JSON o CSV", 1),
                                                   ("8.2.5 Informar errores (RFC 9457)", 1)], True)]),
    ("(9) Tolerancia a fallas", "agr-gateway-or", True, [
        ("9.1 Abrir el circuito de un servicio tras 5 fallos seguidos (503)", 1),
        ("9.2 Probar de nuevo a los 10 s (semiabierto)", 1),
        ("9.3 Reintentar lecturas (solo GET, hasta 2 veces)", 1),
        ("9.4 Consultar el estado de los circuitos", 1)]),
]


def vista_descomposicion():
    blue = ("#dce7fb", "#2f5fb3")
    purple = ("#ece6f8", "#6f42c1")
    red = ("#fde3e3", "#c0392b")
    css = f"""
    .root {{ margin: 0 auto; width: 380px; background: #fff3d6; border: 2.4px solid #c98a00; border-radius: 12px;
             text-align: center; padding: 10px; }}
    .root b {{ font-size: 25px; }} .root div {{ font-size: 15px; color: #5b6170; }}
    .band {{ position: relative; display: grid; grid-template-columns: repeat(6, 1fr); gap: 0 34px; padding-top: 46px; }}
    .band::before {{ content: ""; position: absolute; top: 0; height: 0; border-top: 2.4px solid #1d2433;
                     left: var(--l); right: var(--r); }}
    .mod {{ position: relative; }}
    .mod > .mh::before {{ content: ""; position: absolute; left: 50%; top: -48px; height: 46px; border-left: 2.4px solid #1d2433; }}
    .mh {{ position: relative; border: 2.4px solid; border-radius: 10px; text-align: center; padding: 10px 6px; }}
    .mh b {{ font-size: 18px; }} .mh div {{ font-size: 13.5px; color: #5b6170; }}
    .subs {{ position: relative; display: grid; grid-template-columns: 1fr 1fr; gap: 0 34px; padding-top: 30px; }}
    .subs::before {{ content: ""; position: absolute; top: 14px; left: 25%; right: 25%; border-top: 2.4px solid #1d2433; }}
    .subs::after {{ content: ""; position: absolute; top: 0; left: 50%; height: 14px; border-left: 2.4px solid #1d2433; }}
    .sub > .mh::before {{ content: ""; position: absolute; left: 50%; top: -18px; height: 16px; border-left: 2.4px solid #1d2433; }}
    .list {{ position: relative; margin-left: 18px; padding-top: 10px; }}
    .list::before {{ content: ""; position: absolute; left: 0; top: 0; bottom: 22px; border-left: 2.4px solid #3b4252; }}
    .fn {{ position: relative; margin: 10px 0 0 22px; border: 1.8px solid #5b6573; border-radius: 7px; background: #fff;
           text-align: center; font-size: 14px; padding: 7px 8px; }}
    .fn::before {{ content: ""; position: absolute; left: -24px; top: 50%; width: 22px; border-top: 2.4px solid #3b4252; }}
    .fn.n1 {{ background: {red[0]}; border-color: {red[1]}; }}
    .fn.n2 {{ background: #fff7e0; border-color: #c98a00; }}
    """

    def fns(items):
        cls = {0: "", 1: " n1", 2: " n2"}
        return '<div class="list">' + "".join(f'<div class="fn{cls[n]}">{escape(t)}</div>' for t, n in items) + "</div>"

    def head(title, comp, colors, extra=""):
        f, c = colors
        return (f'<div class="mh" style="background:{f};border-color:{c}"><b>{title}</b>{extra}'
                f'<div>{comp}</div></div>')

    def module(m):
        title, comp, new, items = m
        colors = red if new else blue
        if isinstance(items[0][1], list):
            subs = "".join(
                f'<div class="sub">{head(st, "", red if sn else purple)}{fns(si)}</div>' for st, si, sn in items)
            return f'<div class="mod" style="grid-column:span 2">{head(title, comp, colors)}<div class="subs">{subs}</div></div>'
        return f'<div class="mod">{head(title, comp, colors)}{fns(items)}</div>'

    w_col = "calc((100% - 5 * 34px) / 6)"
    half = f"calc({w_col} / 2)"
    row1 = "".join(module(m) for m in MODULES[:5])
    row2 = "".join(module(m) for m in MODULES[5:])
    body = (f'<div style="padding:16px 26px 16px 76px"><div class="root"><b>AGORA</b><div>sistema de votación electrónica</div></div>'
            f'<div style="height:30px;width:0;margin:0 auto;border-left:2.4px solid #1d2433"></div>'
            f'<div class="band" style="--l:{half};--r:{half}">{row1}</div>'
            f'<div style="position:relative;height:54px"><div style="position:absolute;left:12px;top:-1120px;bottom:0;'
            f'border-left:2.4px solid #1d2433" id="spine"></div></div>'
            f'<div class="band" style="--l:{half};--r:{half}">{row2}</div>'
            f'<div class="legend" style="margin-top:30px"><div class="row">'
            f'<div class="it"><div class="sw" style="background:{blue[0]};border-color:{blue[1]}"></div>Módulo (componente)</div>'
            f'<div class="it"><div class="sw" style="background:{red[0]};border-color:{red[1]}"></div>Módulo nuevo en el P4</div>'
            f'<div class="it"><div class="sw" style="background:{purple[0]};border-color:{purple[1]}"></div>Submódulo</div>'
            f'<div class="it"><div class="sw" style="border-color:#5b6573"></div>Funcionalidad</div>'
            f'<div class="it"><div class="sw" style="background:{red[0]};border-color:{red[1]}"></div>Funcionalidad nueva en el P4</div>'
            f'<div class="it"><div class="sw" style="background:#fff7e0;border-color:#c98a00"></div>Funcionalidad modificada en el P4</div>'
            f'<div class="it"><svg width="44" height="10"><line x1="0" y1="5" x2="44" y2="5" stroke="#1d2433" stroke-width="2.4"/></svg>'
            f'is part of (es parte de)</div></div></div></div>')
    script = """<script>
    // Une las dos filas de módulos con la raíz: una línea vertical por la izquierda, como en el P3.
    addEventListener('load', () => {
      const bands = document.querySelectorAll('.band'), spine = document.getElementById('spine');
      const top1 = bands[0].getBoundingClientRect().top, top2 = bands[1].getBoundingClientRect().top;
      const host = spine.parentElement.getBoundingClientRect();
      const first = bands[0].querySelector('.mh').getBoundingClientRect();
      const x = first.left - host.left - 30;
      spine.style.left = x + 'px'; spine.style.top = (top1 - host.top) + 'px'; spine.style.bottom = (host.bottom - top2) + 'px';
      for (const b of bands) {
        const h = b.querySelector('.mh').getBoundingClientRect();
        const line = document.createElement('div');
        line.style.cssText = `position:absolute;top:-1px;height:0;border-top:2.4px solid #1d2433;left:${x - (b.getBoundingClientRect().left - host.left)}px;width:${h.left + h.width / 2 - host.left - x}px`;
        b.appendChild(line);
      }
    });
    </script>"""
    render("p4_descomposicion", page(2000, body + script, css), 2000, 2900)


VIEWS = {"cc": vista_cc, "despliegue": vista_despliegue, "capas": vista_capas, "descomposicion": vista_descomposicion}

if __name__ == "__main__":
    for name in sys.argv[1:] or VIEWS:
        VIEWS[name]()
