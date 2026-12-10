"""Genera las vistas arquitectónicas del laboratorio 8 (SVG) y sus PNG.

Uso (desde la raíz del repo): python3 lab8/gen_diagramas.py
Salida: lab8/diagramas/*.svg y lab8/evidencias/vista_*.png (requiere google-chrome)

Convención del proyecto (lab7, replacement_activity): mismas formas y colores,
pero todo el texto va en negro (o en blanco sobre los fondos oscuros).
"""
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT_SVG = HERE / "diagramas"
OUT_PNG = HERE / "evidencias"
OUT_SVG.mkdir(exist_ok=True)
OUT_PNG.mkdir(exist_ok=True)

NAVY = "#1f2a52"
GREEN = "#3f9b5c"
RED = "#c0392b"
BLUE = "#2f6fb5"
ORANGE = "#e0a020"
GRAY = "#9aa0b3"
DARK = "#3a3f55"
BLACK = "#000000"
WHITE = "#ffffff"
FONT = "Inter, 'Segoe UI', Helvetica, Arial, sans-serif"

DEFS = f"""
  <defs>
    <marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="9" markerHeight="9" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="{NAVY}"/></marker>
    <marker id="arrg" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="9" markerHeight="9" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="{GREEN}"/></marker>
    <marker id="arrb" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="9" markerHeight="9" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="{BLUE}"/></marker>
    <g id="icon">
      <rect x="0" y="0" width="16" height="20" rx="2" fill="none" stroke-width="1.6"/>
      <rect x="-5" y="4" width="9" height="4" rx="1" stroke-width="1.6"/>
      <rect x="-5" y="12" width="9" height="4" rx="1" stroke-width="1.6"/>
    </g>
  </defs>"""


def svg(w, h, body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
            f'viewBox="0 0 {w} {h}" font-family="{FONT}">{DEFS}\n'
            f'  <rect width="{w}" height="{h}" fill="#ffffff"/>\n{body}</svg>\n')


def text(x, y, s, size=13, weight="400", fill=BLACK, anchor="start", style="", mono=False):
    st = f' font-style="{style}"' if style else ""
    ff = ' font-family="DejaVu Sans Mono, monospace"' if mono else ""
    return (f'  <text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" '
            f'fill="{fill}" text-anchor="{anchor}"{st}{ff}>{s}</text>\n')


def box(x, y, w, h, fill, stroke="none", rx=6, dash="", sw=2):
    d = f' stroke-dasharray="{dash}"' if dash else ""
    return (f'  <rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" '
            f'stroke="{stroke}" stroke-width="{sw}"{d}/>\n')


def line(x1, y1, x2, y2, color=NAVY, marker="arr", dash="", sw=2.2):
    d = f' stroke-dasharray="{dash}"' if dash else ""
    m = f' marker-end="url(#{marker})"' if marker else ""
    return (f'  <line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" '
            f'stroke-width="{sw}"{d}{m}/>\n')


def path(d, color=NAVY, marker="arr", dash="", sw=2.2):
    da = f' stroke-dasharray="{dash}"' if dash else ""
    m = f' marker-end="url(#{marker})"' if marker else ""
    return f'  <path d="{d}" fill="none" stroke="{color}" stroke-width="{sw}"{da}{m}/>\n'


def icon(x, y, stroke, fill):
    return f'  <g transform="translate({x},{y})" stroke="{stroke}" fill="{fill}"><use href="#icon"/></g>\n'


def tag(x, y, w, label):
    """Etiqueta de puerto interno (tcp N)."""
    return (box(x, y, w, 22, "#eceef3", "#b9bdc9", rx=4, sw=1)
            + text(x + w / 2, y + 16, label, 11.5, "700", BLACK, "middle"))


def nodeport(x, y, label=":30080"):
    """Puerto publicado en el nodo (NodePort)."""
    return (box(x, y, 64, 22, ORANGE, rx=4, sw=0)
            + text(x + 32, y + 16, label, 12, "700", WHITE, "middle"))


# ------------------------------------------------------------------ vista de despliegue
PODS = [  # (nombre corto, IP, nodo)
    ("wjkpr", "10.42.0.10", "esteban"),
    ("wp794", "10.42.0.13", "esteban"),
    ("mmhz5", "10.42.1.3", "capitan"),
    ("mt64p", "10.42.1.4", "capitan"),
]
PREFIX = "component-deployment-64b8b98967-"


def sysbox(x, y, w, title, sub, pattern=""):
    b = box(x, y, w, 62, WHITE, GRAY, rx=5, sw=1.5)
    b += text(x + 14, y + 22, title, 13.5, "700")
    b += text(x + 14, y + 40, sub, 11.5)
    if pattern:
        b += text(x + 14, y + 56, pattern, 11, "400", BLACK, style="italic")
    return b


def podbox(x, y, w, short, ip):
    b = box(x, y, w, 100, WHITE, "#2b2f3a", rx=5)
    b += f'  <rect x="{x}" y="{y}" width="6" height="100" fill="{GREEN}"/>\n'
    b += text(x + 20, y + 24, "«pod»", 11)
    b += text(x + 64, y + 25, f"{PREFIX}{short}", 14, "700")
    b += text(x + 20, y + 50, f"IP {ip} · eprietol/reliability-component:latest", 12.5)
    b += text(x + 20, y + 70, "FastAPI + uvicorn · GET / → {message, host}", 12)
    b += text(x + 20, y + 89, "Running · 0 reinicios · label app=reliability-component", 11.5)
    b += tag(x + w - 82, y + 74, 72, "tcp 8000")
    return b


def vista_despliegue():
    W, H = 1600, 1110
    b = ""
    b += text(120, 40, "Actor externo", 15, "700", anchor="middle")
    b += text(752, 40, "Elementos de entorno", 15, "700", anchor="middle")
    b += text(1435, 40, "Elementos de software", 15, "700", anchor="middle")

    # Clúster
    b += box(250, 58, 1005, 852, "#fafbfd", NAVY, rx=12, dash="9 6", sw=1.6)
    b += text(268, 82, "«clúster» Kubernetes k3s v1.37.3+k3s1 · 2 nodos físicos · red de pods 10.42.0.0/16 · servicios 10.43.0.0/16", 13.5, "700")

    # ---- Nodo 1: esteban
    b += box(278, 113, 970, 362, "#e9ebf0", rx=10, sw=0)
    b += box(270, 105, 970, 362, "#f4f5f8", DARK, rx=10)
    b += text(292, 133, "«nodo» PC1 · esteban · control-plane + worker", 15, "700")
    b += text(720, 133, "Tailscale 100.88.208.40 · Ubuntu sobre WSL 2", 12.5)
    b += box(290, 146, 930, 304, "none", GRAY, rx=6, dash="6 5", sw=1.4)
    b += text(306, 168, "«entorno de ejecución» k3s server · containerd", 13, "700")
    b += sysbox(306, 182, 300, "kube-apiserver · scheduler", "controller-manager → ReplicaSet controller", "patrón: Replicación (reconcilia 4 réplicas)")
    b += sysbox(306, 258, 300, "CoreDNS (kube-dns)", "10.43.0.10:53 · *.svc.cluster.local", "patrón: Service Discovery")
    b += sysbox(306, 334, 300, "kube-proxy (reglas iptables)", "NodePort 30080 → endpoints del Service", "patrón: Internal Load Balancing")
    b += podbox(680, 190, 432, *PODS[0][:2])
    b += podbox(680, 310, 432, *PODS[1][:2])
    b += line(606, 365, 676, 245, NAVY, "arr", sw=1.8)
    b += line(606, 365, 676, 360, NAVY, "arr", sw=1.8)
    b += nodeport(240, 354)

    # ---- Enlace Tailscale entre nodos
    b += f'  <line x1="300" y1="467" x2="300" y2="555" stroke="{BLUE}" stroke-width="4" stroke-linecap="round"/>\n'
    b += f'  <circle cx="300" cy="475" r="6" fill="#fff" stroke="{BLUE}" stroke-width="3"/>\n'
    b += f'  <circle cx="300" cy="547" r="6" fill="#fff" stroke="{BLUE}" stroke-width="3"/>\n'
    b += text(316, 500, "Tailscale (VPN WireGuard, red 100.x.x.x)", 12.5, "700")
    b += text(316, 518, "agente → API :6443 · tráfico entre pods (flannel)", 12)

    # ---- Nodo 2: capitan
    b += box(278, 563, 970, 335, "#e9ebf0", rx=10, sw=0)
    b += box(270, 555, 970, 335, "#f4f5f8", DARK, rx=10)
    b += text(292, 583, "«nodo» PC2 · capitan · worker", 15, "700")
    b += text(720, 583, "Tailscale 100.106.98.44", 12.5)
    b += box(290, 596, 930, 280, "none", GRAY, rx=6, dash="6 5", sw=1.4)
    b += text(306, 618, "«entorno de ejecución» k3s agent · containerd", 13, "700")
    b += sysbox(306, 640, 300, "kube-proxy (reglas iptables)", "NodePort 30080 → endpoints del Service", "patrón: Internal Load Balancing")
    b += sysbox(306, 720, 300, "kubelet (agente k3s)", "reporta el estado del nodo al API server", "Ready / NotReady → Hot Spare")
    b += podbox(680, 640, 432, *PODS[2][:2])
    b += podbox(680, 760, 432, *PODS[3][:2])
    b += line(606, 671, 676, 690, NAVY, "arr", sw=1.8)
    b += line(606, 671, 676, 805, NAVY, "arr", sw=1.8)
    b += nodeport(240, 660)

    # Llave: réplicas hot repartidas
    b += path("M1120,190 h14 v670 h-14", GREEN, None, sw=1.8)
    b += text(812, 498, "Replicación + Hot Spare: replicas: 4, todas activas", 12.5, "700")
    b += text(812, 516, "anti-afinidad por hostname → 2 pods por nodo", 12.5, "700")

    # ---- Cliente
    b += box(20, 400, 200, 74, NAVY, rx=37, sw=0)
    b += text(120, 432, "Cliente HTTP", 16, "700", WHITE, "middle")
    b += text(120, 454, "curl desde cada nodo", 12, "400", WHITE, "middle")
    b += text(22, 330, "http://100.88.208.40:30080", 11.5, "700")
    b += text(22, 705, "http://100.106.98.44:30080", 11.5, "700")
    b += path("M120,400 C120,365 180,365 236,365", NAVY)
    b += path("M120,474 C120,671 180,671 236,671", NAVY)

    # ---- Elementos de software
    sw_x, sw_w = 1300, 270
    centers = [240, 360, 690, 810]
    for i, ((short, _ip, _n), cy) in enumerate(zip(PODS, centers), 1):
        b += box(sw_x, cy - 23, sw_w, 46, "#e3f1e6", GREEN, rx=4, sw=1.8)
        b += icon(sw_x + 18, cy - 10, GREEN, "#e3f1e6")
        b += text(sw_x + 150, cy - 3, f"réplica {i}", 14, "700", anchor="middle")
        b += text(sw_x + 150, cy + 15, "reliability-component", 12, anchor="middle")
        b += line(sw_x - 2, cy, 1116, cy, GREEN, "arrg", "4 4", 1.8)

    # Service: se despliega como reglas de kube-proxy en ambos nodos + entrada DNS
    b += box(sw_x, 512, sw_w, 56, "#fbe3e1", RED, rx=4, sw=1.8)
    b += icon(sw_x + 18, 530, RED, "#fbe3e1")
    b += text(sw_x + 150, 535, "component-service", 13.5, "700", anchor="middle")
    b += text(sw_x + 150, 554, "ClusterIP 10.43.34.10 · NodePort", 11.5, anchor="middle")
    b += path(f"M{sw_x - 2},540 H640 V425 H560 V400", GREEN, "arrg", "4 4", 1.8)
    b += path("M640,540 V628 H560 V636", GREEN, "arrg", "4 4", 1.8)

    # ---- Convenciones
    y0 = 930
    b += box(20, y0, 1560, 165, WHITE, "#d6d9e0", rx=8, sw=1)
    b += text(40, y0 + 26, "Convenciones", 13, "700")
    r1, r2, r3 = y0 + 40, y0 + 74, y0 + 108
    b += box(40, r1, 28, 18, "#f4f5f8", DARK, rx=3, sw=1.6) + text(76, r1 + 14, "Nodo físico", 12.5)
    b += box(190, r1, 28, 18, "none", GRAY, rx=3, dash="4 3", sw=1.2) + text(226, r1 + 14, "Entorno de ejecución (k3s)", 12.5)
    b += box(430, r1, 28, 18, "none", NAVY, rx=3, dash="5 4", sw=1.4) + text(466, r1 + 14, "Clúster", 12.5)
    b += box(560, r1, 28, 18, WHITE, "#2b2f3a", rx=3, sw=1.6)
    b += f'  <rect x="560" y="{r1}" width="5" height="18" fill="{GREEN}"/>\n'
    b += text(596, r1 + 14, "Pod (contenedor de la réplica)", 12.5)
    b += box(830, r1, 28, 18, WHITE, GRAY, rx=3, sw=1.4) + text(866, r1 + 14, "Componente de sistema de Kubernetes", 12.5)
    b += tag(1140, r1 - 2, 58, "tcp N") + text(1206, r1 + 14, "Puerto interno del pod", 12.5)
    b += nodeport(40, r2 - 2, ":N") + text(112, r2 + 14, "Puerto publicado en el nodo (NodePort)", 12.5)
    b += f'  <line x1="420" y1="{r2 + 9}" x2="460" y2="{r2 + 9}" stroke="{BLUE}" stroke-width="4"/>\n'
    b += f'  <circle cx="440" cy="{r2 + 9}" r="6" fill="#fff" stroke="{BLUE}" stroke-width="3"/>\n'
    b += text(470, r2 + 14, "Red VPN Tailscale entre nodos", 12.5)
    b += box(720, r2, 28, 18, "#e3f1e6", GREEN, rx=3, sw=1.6) + text(756, r2 + 14, "Lógica (réplica)", 12.5)
    b += box(890, r2, 28, 18, "#fbe3e1", RED, rx=3, sw=1.6) + text(926, r2 + 14, "Entrada (Service)", 12.5)
    b += line(1070, r2 + 9, 1114, r2 + 9, GREEN, "arrg", "4 4", 1.8) + text(1124, r2 + 14, "deployed_in (asignación)", 12.5)
    b += line(40, r3 + 9, 84, r3 + 9, NAVY, "arr", sw=2) + text(94, r3 + 14, "Petición HTTP (acceso externo y reparto de kube-proxy)", 12.5)
    b += text(40, r3 + 42, "Fuente: reliability-component/component-deployment.yaml y component-service.yaml; distribución de pods "
              "tomada de la evidencia E02 (kubectl get pods -o wide, 09/12/2026).", 11.5)
    return svg(W, H, b)


# ------------------------------------------------------------------ vista C&C
def vista_cc():
    W, H = 1500, 960
    b = ""
    b += text(140, 40, "Actores", 15, "700", anchor="middle")
    b += text(560, 40, "Descubrimiento y punto de entrada", 15, "700", anchor="middle")
    b += text(1140, 40, "Pool de réplicas (Deployment)", 15, "700", anchor="middle")

    # Actores
    b += box(40, 128, 200, 74, NAVY, rx=37, sw=0)
    b += text(140, 160, "Cliente interno", 16, "700", WHITE, "middle")
    b += text(140, 182, "pod debug (busybox)", 12, "400", WHITE, "middle")
    b += box(40, 350, 200, 74, NAVY, rx=37, sw=0)
    b += text(140, 382, "Cliente HTTP", 16, "700", WHITE, "middle")
    b += text(140, 404, "curl &lt;IP nodo&gt;:30080", 12, "400", WHITE, "middle")

    # CoreDNS
    b += box(410, 95, 300, 140, "#e6eef8", BLUE, rx=6)
    b += icon(430, 112, BLUE, "#e6eef8")
    b += text(460, 128, "CoreDNS (kube-dns)", 17, "700")
    b += text(430, 158, "10.43.0.10:53", 13)
    b += text(430, 180, "component-service.default.svc", 13)
    b += text(430, 198, ".cluster.local → 10.43.34.10", 13)
    b += text(430, 222, "patrón: Service Discovery", 11.5, style="italic")
    b += line(240, 160, 406, 160, NAVY)
    b += text(323, 150, "DNS (nslookup)", 12.5, "700", anchor="middle")

    # Service
    b += box(410, 300, 300, 200, "#fbe3e1", RED, rx=6)
    b += icon(430, 317, RED, "#fbe3e1")
    b += text(460, 333, "component-service", 17, "700")
    b += text(430, 365, "Service tipo NodePort", 13)
    b += text(430, 387, "ClusterIP 10.43.34.10 · puerto 80", 13)
    b += text(430, 409, "targetPort 8000 · nodePort 30080", 13)
    b += text(430, 431, "selector app=reliability-component", 13)
    b += text(430, 462, "patrón: Internal Load Balancing", 11.5, style="italic")
    b += text(430, 480, "(lo implementa kube-proxy en cada nodo)", 11.5, style="italic")
    b += box(398, 375, 24, 24, WHITE, RED, rx=0)
    b += text(394, 420, ":30080", 11, "700", anchor="end")
    b += line(240, 387, 396, 387, NAVY)
    b += text(318, 377, "HTTP GET /", 12.5, "700", anchor="middle")
    # cliente interno usa el nombre una vez resuelto
    b += path("M180,202 C180,300 300,330 396,330", NAVY, "arr", "6 5", 1.8)
    b += text(250, 268, "HTTP a component-service:80", 11.5, "700")
    b += line(560, 235, 560, 296, BLUE, "arrb", "4 4", 1.6)
    b += text(570, 272, "resuelve a la ClusterIP", 11.5)

    # Propiedad del conector
    b += box(400, 560, 420, 150, "#fff8e6", "#d99a1e", rx=8, sw=1.6)
    b += text(420, 588, "Conector Service → pods · propiedad: reparto", 13.5, "700")
    b += text(420, 614, "kube-proxy elige un endpoint por petición (iptables)", 12.5)
    b += text(420, 636, "Endpoints = pods Ready con app=reliability-component", 12.5)
    b += text(420, 658, "Un pod que cae sale de Endpoints y no recibe tráfico", 12.5)
    b += text(420, 690, "El cliente nunca conoce las IP de los pods", 11.5, style="italic")
    b += line(700, 560, 760, 412, "#d99a1e", None, "4 4", 1.4)

    # Pool
    b += box(880, 70, 560, 650, "#f6faf7", GREEN, rx=10, dash="7 5", sw=1.6)
    b += text(900, 98, "component-deployment · replicas: 4 · ninguna es primaria", 14, "700")
    b += text(900, 118, "Hot Spare: las 4 réplicas ya atienden; si una cae, las demás siguen", 12)
    reps = [("wjkpr", "esteban", "10.42.0.10"), ("wp794", "esteban", "10.42.0.13"),
            ("mmhz5", "capitan", "10.42.1.3"), ("mt64p", "capitan", "10.42.1.4")]
    for i, (short, node, ip) in enumerate(reps):
        y = 140 + i * 142
        b += box(920, y, 480, 118, "#e3f1e6", GREEN, rx=6)
        b += icon(940, y + 17, GREEN, "#e3f1e6")
        b += text(970, y + 33, f"réplica {i + 1} · …-{short}", 17, "700")
        b += text(940, y + 62, f"nodo {node} · pod {ip} · uvicorn :8000", 13)
        b += text(940, y + 84, "FastAPI · GET / → {message, host}", 13)
        b += text(940, y + 104, "host = hostname del pod (identifica la réplica)", 11.5)
        b += path(f"M710,400 C800,400 800,{y + 59} 916,{y + 59}", NAVY, "arr", sw=2)
    b += f'  <circle cx="710" cy="400" r="5" fill="{NAVY}"/>\n'

    # ReplicaSet controller
    b += box(920, 760, 480, 96, "#e6eef8", BLUE, rx=6)
    b += icon(940, 776, BLUE, "#e6eef8")
    b += text(970, 792, "ReplicaSet controller", 17, "700")
    b += text(940, 820, "estado deseado: 4 réplicas · si falta una, crea otra", 13)
    b += text(940, 842, "patrón: Replicación", 11.5, style="italic")
    b += line(1160, 758, 1160, 724, BLUE, "arrb", "4 4", 1.8)
    b += text(1172, 746, "vigila y crea pods", 12, "700")

    # Convenciones
    y0 = 880
    b += box(40, y0, 1400, 64, WHITE, "#d6d9e0", rx=8, sw=1)
    b += text(60, y0 + 24, "Convenciones", 13, "700")
    r = y0 + 34
    b += box(60, r, 26, 16, "#fbe3e1", RED, rx=3, sw=1.6) + text(94, r + 13, "Entrada (Service)", 12.5)
    b += box(230, r, 26, 16, "#e3f1e6", GREEN, rx=3, sw=1.6) + text(264, r + 13, "Lógica (réplica)", 12.5)
    b += box(390, r, 26, 16, "#e6eef8", BLUE, rx=3, sw=1.6) + text(424, r + 13, "Componente de Kubernetes", 12.5)
    b += box(620, r, 16, 16, WHITE, RED, rx=0, sw=1.8) + text(644, r + 13, "Puerto expuesto", 12.5)
    b += line(770, r + 8, 814, r + 8, NAVY, "arr", sw=2) + text(824, r + 13, "Conector HTTP / DNS", 12.5)
    b += line(990, r + 8, 1034, r + 8, BLUE, "arrb", "4 4", 1.6) + text(1044, r + 13, "Control / resolución", 12.5)
    b += text(1210, r + 13, "Fuente: reliability-component/", 12.5)
    return svg(W, H, b)



# ------------------------------------------------------------------ gráfico: reparto de E03/E04
GRAY_FILL = "#d9dce3"
HATCH = """
  <defs><pattern id="hatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
    <rect width="8" height="8" fill="#eceef3"/><line x1="0" y1="0" x2="0" y2="8" stroke="#9aa0b3" stroke-width="3"/>
  </pattern></defs>"""


def grafico_balanceo():
    W, H = 1000, 400
    b = HATCH
    b += text(30, 38, "Respuestas por pod al llamar al NodePort 30080 (E03 y E04)", 19, "700")
    b += text(30, 62, "Cada barra cuenta las peticiones que respondió ese pod; «sin respuesta» = se agotó --max-time.", 13.5)
    panels = [
        ("Desde esteban · 10 peticiones (E03)", [5, 3, 0, 0, 2]),
        ("Desde capitan · 6 peticiones (E04)", [0, 0, 0, 5, 1]),
    ]
    cats = [("…-wp794", "esteban", GREEN), ("…-wjkpr", "esteban", GREEN),
            ("…-mmhz5", "capitan", BLUE), ("…-mt64p", "capitan", BLUE),
            ("sin respuesta", "", "url(#hatch)")]
    unit, bar_h, gap = 46, 26, 14
    for pi, (title, vals) in enumerate(panels):
        x0 = 30 + pi * 490
        y0 = 100
        b += text(x0, y0, title, 15, "700")
        bx = x0 + 160
        top = y0 + 18
        # eje base y rejilla recesiva
        for k in range(0, 6):
            gx = bx + k * unit
            b += f'  <line x1="{gx}" y1="{top}" x2="{gx}" y2="{top + 5 * (bar_h + gap)}" stroke="#eceef3" stroke-width="1"/>\n'
            b += text(gx, top + 5 * (bar_h + gap) + 18, str(k), 12, anchor="middle")
        b += f'  <line x1="{bx}" y1="{top}" x2="{bx}" y2="{top + 5 * (bar_h + gap)}" stroke="#555" stroke-width="1.2"/>\n'
        for ci, ((name, node, color), v) in enumerate(zip(cats, vals)):
            y = top + 8 + ci * (bar_h + gap)
            b += text(x0, y + 12, name, 13.5, "700")
            if node:
                b += text(x0, y + 27, f"pod en {node}", 11.5)
            if v:
                w = v * unit
                b += (f'  <path d="M{bx},{y} H{bx + w - 4} Q{bx + w},{y} {bx + w},{y + 4} V{y + bar_h - 4} '
                      f'Q{bx + w},{y + bar_h} {bx + w - 4},{y + bar_h} H{bx} Z" fill="{color}"/>\n')
            b += text(bx + v * unit + 8, y + 18, str(v), 14, "700")
    # leyenda
    ly = H - 22
    b += box(30, ly - 13, 16, 16, GREEN, rx=3, sw=0) + text(54, ly, "pod en esteban", 13)
    b += box(190, ly - 13, 16, 16, BLUE, rx=3, sw=0) + text(214, ly, "pod en capitan", 13)
    b += box(350, ly - 13, 16, 16, "url(#hatch)", rx=3, sw=0) + text(374, ly, "sin respuesta", 13)
    b += text(520, ly, "Ninguna petición la atendió un pod del otro nodo (ver §4.3).", 13, style="italic")
    return svg(W, H, b)


# ------------------------------------------------------------------ línea de tiempo: E06/E07
def linea_tiempo():
    W, H = 1000, 400
    b = ""
    b += text(30, 38, "Recuperación de una réplica borrada (eventos de E07, resolución de 1 s)", 19, "700")
    b += text(30, 62, "t = 0 es el borrado de …-wp794 (hace 3 min 10 s en kubectl get events).", 13.5)
    x0, sx, ay = 110, 190, 225   # x de t=0, píxeles por segundo, y del eje
    # banda: 3 réplicas atendiendo
    b += box(x0, ay - 22, 3 * sx, 44, "#e3f1e6", rx=4, sw=0)
    b += text(x0 + 1.5 * sx, ay + 6, "3 réplicas activas atienden mientras llega la nueva (Hot Spare)", 13, "700", anchor="middle")
    b += box(x0 + 3 * sx, ay - 22, 1 * sx + 40, 44, "#cfe8d6", rx=4, sw=0)
    b += text(x0 + 3.5 * sx + 20, ay + 6, "4 réplicas", 13, "700", anchor="middle")
    b += f'  <line x1="{x0 - 20}" y1="{ay + 30}" x2="{x0 + 4 * sx + 60}" y2="{ay + 30}" stroke="#555" stroke-width="1.2"/>\n'
    for t in range(0, 5):
        gx = x0 + t * sx
        b += f'  <line x1="{gx}" y1="{ay + 30}" x2="{gx}" y2="{ay + 36}" stroke="#555" stroke-width="1.2"/>\n'
        b += text(gx, ay + 54, f"{t} s", 13, anchor="middle")
    events = [  # (t, arriba?, título, detalle, color)
        (0, True, "Killing …-wp794", "se borra la réplica", RED),
        (0, False, "SuccessfulCreate …-hbts4", "el ReplicaSet crea el reemplazo", NAVY),
        (2, True, "Pulling", "eprietol/reliability-component:latest", NAVY),
        (3, False, "Pulled (1,026 s) → Created → Started", "el contenedor arranca", GREEN),
        (4, True, "Running · AGE 4s", "kubectl get pods -w (E06)", GREEN),
    ]
    for t, up, title, sub, color in events:
        gx = x0 + t * sx
        if up:
            b += f'  <line x1="{gx}" y1="{ay - 22}" x2="{gx}" y2="{ay - 70}" stroke="{color}" stroke-width="2"/>\n'
            b += f'  <circle cx="{gx}" cy="{ay - 74}" r="6" fill="{color}"/>\n'
            b += text(gx, ay - 108, title, 14, "700", anchor="middle")
            b += text(gx, ay - 90, sub, 12, anchor="middle")
        else:
            b += f'  <line x1="{gx}" y1="{ay + 60}" x2="{gx}" y2="{ay + 92}" stroke="{color}" stroke-width="2"/>\n'
            b += f'  <circle cx="{gx}" cy="{ay + 96}" r="6" fill="{color}"/>\n'
            b += text(gx, ay + 124, title, 14, "700", anchor="middle")
            b += text(gx, ay + 142, sub, 12, anchor="middle")
    return svg(W, H, b)


def render(name, content, w, h):
    svg_path = OUT_SVG / f"{name}.svg"
    svg_path.write_text(content, encoding="utf-8")
    png_path = OUT_PNG / f"{name}.png"
    subprocess.run(
        ["google-chrome", "--headless", "--disable-gpu", "--hide-scrollbars",
         "--force-device-scale-factor=2", f"--window-size={w},{h}",
         f"--screenshot={png_path}", svg_path.as_uri()],
        check=True, capture_output=True,
    )
    print("OK", svg_path.relative_to(HERE.parent), "→", png_path.relative_to(HERE.parent))


if __name__ == "__main__":
    render("vista_despliegue", vista_despliegue(), 1600, 1110)
    render("vista_cc", vista_cc(), 1500, 960)
    render("grafico_balanceo", grafico_balanceo(), 1000, 400)
    render("linea_tiempo_replicacion", linea_tiempo(), 1000, 400)
