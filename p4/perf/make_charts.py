"""p4/perf · gráficas y tabla resumen de las pruebas de rendimiento del P4 (PLAN_P4 §6).

Lee las corridas de results/<AAAAMMDDTHHMMSS>_<prueba>_<config>/ que deja run.sh y genera en p4/perf/charts/:

    r1_lb_lectura.png      Rendimiento 1 · Load Balancer, carga de lectura: req/s y p95 con 1, 2 y 3 réplicas
    r1_lb_voto.png         Rendimiento 1 · Load Balancer, carga de voto: votos/s y p95 del voto con 1, 2 y 3 réplicas
    r1_lb_escalabilidad.png  capacidad máxima relativa a 1 réplica, frente al escalado ideal
    r1_lb_cpu.png          CPU por componente durante la lectura con 1, 2 y 3 réplicas (dónde queda el cuello)
    r2_cache.png           Rendimiento 2 · Cache-Aside: req/s, p95 y CPU de agr-elections-db con la caché apagada y encendida
    r5_<etiqueta>.png      carga constante de las pruebas de confiabilidad: errores por segundo con las marcas de mark.sh
y results/RESUMEN.md con todas las tablas, la variación entre repeticiones (se marca si pasa del 10 %) y la tasa de HIT.

Etiquetas (las pone run-all.sh): base_lectura-1x-run<k>, base_voto-1x-run<k> (línea base = 1 réplica del Load
Balancer), lb_lectura-<n>x-run<k>, lb_voto-<n>x-run<k>, cache_lectura-off-run<k>, cache_lectura-on-run<k>; cualquier
corrida de r5-steady.js genera su propia gráfica.

    .venv/bin/pip install matplotlib
    .venv/bin/python p4/perf/make_charts.py [carpeta_de_resultados]
"""
import csv
import gzip
import json
import math
import re
import statistics
import sys
import textwrap
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import FixedLocator, FuncFormatter, NullLocator  # noqa: E402

HERE = Path(__file__).resolve().parent
RESULTS = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else HERE / "results"
CHARTS = HERE / "charts" if len(sys.argv) <= 1 else RESULTS.parent / "charts"

# Paleta del P3 (p3/perf/make_charts.py): mismos colores en todas las gráficas.
BLUE, ORANGE, AQUA, PURPLE, RED = "#2a78d6", "#eb6834", "#1baf7a", "#7a5cc7", "#d23c3c"
INK, INK2, MUTED, GRID, SURFACE = "#0b0b0b", "#52514e", "#8a8984", "#e6e5e0", "#fcfcfb"
REPLICA_COLORS = {1: MUTED, 2: BLUE, 3: ORANGE, 4: AQUA, 5: PURPLE}

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 10,
    "axes.edgecolor": GRID, "axes.labelcolor": INK2,
    "xtick.color": MUTED, "ytick.color": MUTED, "axes.titlecolor": INK,
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE,
})

RUN_RE = re.compile(r"^(\d{8}T\d{6})_(.+)$")


# ---------------------------------------------------------------- lectura de corridas
def runs():
    """{etiqueta: carpeta más reciente} para cada corrida con summary.json."""
    out = {}
    for d in sorted(RESULTS.iterdir()) if RESULTS.exists() else []:
        m = RUN_RE.match(d.name)
        if m and d.is_dir() and (d / "summary.json").exists():
            out[m.group(2)] = d  # orden por fecha: queda la más reciente
    return out


def summary(d):
    data = json.loads((d / "summary.json").read_text())
    data.pop("raw", None)
    return data


def config(d):
    cfg = {}
    for line in (d / "config.txt").read_text().splitlines() if (d / "config.txt").exists() else []:
        if ":" in line and not line.startswith("=="):
            k, v = line.split(":", 1)
            cfg[k.strip()] = v.strip()
    return cfg


def read_csv(path):
    if not path.exists():
        return []
    with path.open() as f:
        return list(csv.DictReader(f))


def requests_csv(d):
    """Filas http_reqs y http_req_duration de requests.csv.gz (sin las peticiones de setup)."""
    p = d / "requests.csv.gz"
    if not p.exists():
        return [], []
    reqs, durs = [], []
    with gzip.open(p, "rt") as f:
        for r in csv.DictReader(f):
            if r["group"] == "::setup":
                continue
            if r["metric_name"] == "http_reqs":
                reqs.append((int(r["timestamp"]), int(r["status"] or 0)))
            elif r["metric_name"] == "http_req_duration":
                durs.append((int(r["timestamp"]), float(r["metric_value"])))
    return reqs, durs


def group_repeats(all_runs, carga, fijo=False):
    """{n_réplicas: [(etiqueta, carpeta), ...]} para base_<carga>-1x-run<k> y lb_<carga>-<n>x-run<k>.

    Con fijo=True devuelve en cambio las corridas <n>xc: agr-election-lo fijo en agora-control (nodeSelector), el nodo
    más rápido. Se separan porque con 1 réplica el resultado depende de en qué nodo quedó el pod: en las corridas 1x
    Kubernetes lo puso en agora-worker (4 hilos), y con la réplica en agora-control la capacidad es otra."""
    out = defaultdict(list)
    for label, d in all_runs.items():
        m = re.match(rf"^(?:base|lb)_{re.escape(carga)}-(\d+)x(c?)(?:-run\d+)?$", label)
        if m and bool(m.group(2)) == fijo:
            out[int(m.group(1))].append((label, d))
    return dict(sorted(out.items()))


def group_cache(all_runs):
    """{'off'|'on': [(etiqueta, carpeta), ...]} para cache_lectura-<estado>-run<k>."""
    out = defaultdict(list)
    for label, d in all_runs.items():
        m = re.match(r"^cache_lectura-(off|on)(?:-run\d+)?$", label)
        if m:
            out[m.group(1)].append((label, d))
    return {k: out[k] for k in ("off", "on") if k in out}


def cache_counts(d):
    """(hits, misses) durante la corrida, de cache.txt (antes y después)."""
    p = d / "cache.txt"
    if not p.exists():
        return None
    vals = {m[0]: (int(m[1]), int(m[2]))
            for m in re.findall(r"^(antes|despues):\s+hits=(\d+) misses=(\d+)", p.read_text(), re.M)}
    if "antes" not in vals or "despues" not in vals:
        return None
    return vals["despues"][0] - vals["antes"][0], vals["despues"][1] - vals["antes"][1]


def mean_levels(sums):
    """Promedia nivel por nivel las repeticiones de una misma configuración."""
    by_vus = defaultdict(list)
    for s in sums:
        for lv in s["levels"]:
            by_vus[lv["vus"]].append(lv)
    levels = []
    for vus, lvs in sorted(by_vus.items()):
        avg = {k: statistics.mean(lv[k] for lv in lvs) for k in ("rps", "p50_ms", "p95_ms", "p99_ms", "error_rate", "iterations")}
        avg["vus"] = vus
        avg["n"] = len(lvs)
        avg["spread_rps"] = (max(lv["rps"] for lv in lvs) - min(lv["rps"] for lv in lvs)) / avg["rps"] if avg["rps"] else 0
        eps = defaultdict(list)
        for lv in lvs:
            for name, e in lv.get("endpoints", {}).items():
                eps[name].append(e)
        avg["endpoints"] = {n: {k: statistics.mean(e[k] for e in es) for k in ("p50_ms", "p95_ms", "error_rate")} for n, es in eps.items()}
        levels.append(avg)
    return levels


# ---------------------------------------------------------------- estilo
def style(ax, title, ylabel, xlabel=None):
    ax.set_title(title, loc="left", fontsize=11.5, fontweight="bold", pad=10)
    ax.set_ylabel(ylabel)
    if xlabel:
        ax.set_xlabel(xlabel)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)


def vus_axis(ax, vus):
    ax.set_xscale("log")
    ax.xaxis.set_major_locator(FixedLocator(vus))
    ax.xaxis.set_minor_locator(NullLocator())
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
    ax.set_xlabel("Usuarios virtuales (escala log)")


def line(ax, x, y, color, label, style_="-", marker="o"):
    ax.plot(x, y, color=color, linewidth=2, linestyle=style_, marker=marker, markersize=5,
            markeredgecolor=SURFACE, markeredgewidth=1.2, label=label, zorder=3)


def header(fig, title, note):
    fig.text(0.045, 0.975, title, fontsize=13, fontweight="bold", color=INK, va="top")
    width = int(fig.get_figwidth() * 15)   # caracteres que caben a 8,5 pt: el pie no se corta a la derecha
    fig.text(0.045, 0.015, textwrap.fill(note, width), fontsize=8.5, color=MUTED, va="bottom")


# ---------------------------------------------------------------- rodilla
def knee(x, y, err, p95):
    """Índice de la rodilla: el último nivel antes de que el sistema deje de seguir a la carga.

    El paso del nivel i al i+1 ya está saturado si (a) el error llega a 1 % o más, (b) las respuestas correctas por
    segundo suben menos de la mitad de lo que suben los usuarios, o (c) el p95 se multiplica por más de 3. La rodilla es
    el nivel i del primer paso saturado. None si ningún paso del rango probado se satura."""
    for i in range(len(x) - 1):
        grow_load = x[i + 1] / x[i] - 1
        grow_rate = y[i + 1] / y[i] - 1 if y[i] else 0
        if err[i + 1] >= 0.01 or grow_rate < 0.5 * grow_load or p95[i + 1] > 3 * p95[i]:
            return i
    return None


# Posición de cada etiqueta (puntos) para que no tapen la leyenda ni las otras curvas.
KNEE_OFFSETS = {("rps", 1): (-95, 28), ("rps", 2): (32, -66), ("rps", 3): (-60, 40), ("rps", "fijo"): (34, -128),
                ("votos", 1): (18, 30), ("votos", 2): (18, 30), ("votos", 3): (-100, 26),
                ("cache", "off"): (-95, 28), ("cache", "on"): (14, -46)}


def mark_knee(ax, x, y, i, color, k, text, unit):
    """Anillo sobre el punto de la rodilla y su valor."""
    ax.scatter([x[i]], [y[i]], s=190, facecolors="none", edgecolors=color, linewidths=2.2, zorder=4)
    if text:
        ax.annotate(f"rodilla · {x[i]:g} usuarios\n{text}", (x[i], y[i]), textcoords="offset points",
                    xytext=KNEE_OFFSETS.get(k, (14, -46)), fontsize=8.3, color=color, fontweight="bold",
                    arrowprops=dict(arrowstyle="-", color=color, lw=1), zorder=5,
                    bbox=dict(boxstyle="round,pad=0.25", fc=SURFACE, ec=color, lw=0.8))
    KNEES.append((ax.get_title() or "", x[i], y[i], unit))


KNEES = []


def save(fig, name):
    CHARTS.mkdir(parents=True, exist_ok=True)
    fig.savefig(CHARTS / name, dpi=150)
    plt.close(fig)
    print("gráfica:", (CHARTS / name).relative_to(HERE.parent.parent) if CHARTS.is_relative_to(HERE.parent.parent) else CHARTS / name)


def fmt_ms(v):
    return f"{v / 1000:.2f} s" if v >= 1000 else f"{v:.0f} ms"


# ---------------------------------------------------------------- RD1
def capacity(levels):
    """Mayor req/s exitosas en un nivel con menos de 1 % de error (o el mejor nivel si todos fallan más)."""
    good = [lv for lv in levels if lv["error_rate"] < 0.01]
    pool = good or levels
    return max(lv["rps"] * (1 - lv["error_rate"]) for lv in pool)


def rd1_chart(groups, test, name, title, ep_name, rate_key, rate_label, fijo=None):
    if not groups:
        return
    fig, (a, b) = plt.subplots(1, 2, figsize=(14, 5.2))
    fig.subplots_adjust(left=0.06, right=0.97, top=0.80, bottom=0.17, wspace=0.25)
    vus = sorted({lv["vus"] for lvls in groups.values() for lv in lvls})
    knees_found = []
    for n, lvls in groups.items():
        x = [lv["vus"] for lv in lvls]
        if rate_key == "rps":
            y = [lv["rps"] * (1 - lv["error_rate"]) for lv in lvls]
        else:  # votos/s: cada iteración exitosa es un voto
            y = [lv["iterations"] * (1 - lv["error_rate"]) / max(1, LEVEL_SECONDS) for lv in lvls]
        line(a, x, y, REPLICA_COLORS.get(n, INK), f"{n} réplica{'s' if n > 1 else ''}")
        p95 = [lv["endpoints"].get(ep_name, {}).get("p95_ms", lv["p95_ms"]) if ep_name else lv["p95_ms"] for lv in lvls]
        line(b, x, p95, REPLICA_COLORS.get(n, INK), f"{n} réplica{'s' if n > 1 else ''}")
        k = knee(x, y, [lv["error_rate"] for lv in lvls], p95)
        unit = "req/s" if rate_key == "rps" else "votos/s"
        if k is not None:
            mark_knee(a, x, y, k, REPLICA_COLORS.get(n, INK), ("rps" if rate_key == "rps" else "votos", n), f"{y[k]:.0f} {unit}" if y[k] >= 20 else f"{y[k]:.1f} {unit}", unit)
            mark_knee(b, x, p95, k, REPLICA_COLORS.get(n, INK), 0, "", "ms")
        knees_found.append((n, k))
        b.annotate(fmt_ms(p95[-1]), (x[-1], p95[-1]), textcoords="offset points", xytext=(6, 0),
                   fontsize=8.5, color=INK2, va="center")
    for n, lvls in (fijo or {}).items():
        x = [lv["vus"] for lv in lvls]
        lab = f"{n} réplica, election en agora-control"
        y = [lv["rps"] * (1 - lv["error_rate"]) for lv in lvls]
        p95 = [lv["p95_ms"] for lv in lvls]
        line(a, x, y, INK2, lab, style_="--")
        line(b, x, p95, INK2, lab, style_="--")
        k = knee(x, y, [lv["error_rate"] for lv in lvls], p95)
        if k is not None:
            mark_knee(a, x, y, k, INK2, ("rps", "fijo"), f"{y[k]:.0f} req/s", "req/s")
            mark_knee(b, x, p95, k, INK2, 0, "", "ms")
    style(a, f"{test} · {rate_label}", rate_label)
    style(b, f"{test} · latencia p95{' de ' + ep_name if ep_name else ''}", "p95 (ms)")
    for ax in (a, b):
        vus_axis(ax, vus)
        ax.set_ylim(bottom=0)
    a.legend(frameon=False, loc="upper left")
    sin = [n for n, k in knees_found if k is None]
    nota_sin = (f" Sin rodilla en el rango probado con {', '.join(str(n) for n in sin)} réplica(s)." if sin else "")
    header(fig, title, "Anillo: rodilla (último nivel antes de que la tasa deje de seguir a la carga: error ≥ 1 %, la tasa "
                       "sube menos de la mitad que los usuarios o el p95 se triplica)." + nota_sin + " "
                       "Réplicas de agr-gateway-or y de agr-election-lo (las dos con el mismo número), proxy con least_conn. "
                       "Promedio de las repeticiones." + (" 1 réplica: election en agora-worker (donde la puso Kubernetes); "
                       "punteada: fija en agora-control." if fijo else " Fuente: p4/perf/results/"))
    save(fig, name)


def rd1_scaling(g1, g2, f1=None):
    if not g1 and not g2:
        return
    fig, ax = plt.subplots(figsize=(9, 6))
    fig.subplots_adjust(left=0.1, right=0.93, top=0.84, bottom=0.30)
    for groups, color, label in ((g1, BLUE, "carga de lectura"), (g2, ORANGE, "carga de login y voto")):
        if not groups:
            continue
        ns = list(groups)
        caps = [capacity(groups[n]) for n in ns]
        rel = [c / caps[0] for c in caps]
        line(ax, ns, rel, color, f"{label} (1 réplica = {caps[0]:.0f} req/s)")
        for n, r, c in zip(ns, rel, caps):
            if n == ns[0]:
                continue   # el punto de 1 réplica es ×1 por definición; su req/s va en la leyenda
            ax.annotate(f"×{r:.2f}\n{c:.0f} req/s", (n, r), textcoords="offset points", xytext=(8, -4),
                        fontsize=8, color=INK2)
    if f1 and g1 and 1 in f1:
        cap_f = capacity(f1[1])
        ns = list(g1)
        rel = [1.0] + [capacity(g1[n]) / cap_f for n in ns[1:]]
        line(ax, ns, rel, BLUE, f"lectura, frente a 1 réplica en agora-control ({cap_f:.0f} req/s)", style_="--", marker="s")
        for n, r in zip(ns[1:], rel[1:]):
            ax.annotate(f"×{r:.2f}", (n, r), textcoords="offset points", xytext=(8, -12), fontsize=8, color=BLUE)
    ns_all = sorted(set(g1) | set(g2))
    ax.plot(ns_all, ns_all, color=MUTED, linestyle=":", linewidth=1.5, label="escalado ideal (lineal)")
    ax.axhline(1.3, color=RED, linewidth=0.8, linestyle="--")
    ax.annotate("medida (c) de R1: ×1,3", (ns_all[0], 1.3), textcoords="offset points", xytext=(4, 4), fontsize=8, color=RED)
    ax.xaxis.set_major_locator(FixedLocator(ns_all))
    style(ax, "Capacidad máxima relativa a 1 réplica", "capacidad / capacidad con 1 réplica", "réplicas del gateway y de agr-election-lo")
    ax.set_ylim(bottom=0)
    ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.14), ncol=2, fontsize=8.5)
    header(fig, "Rendimiento 1 · ¿Sube la capacidad al agregar réplicas?",
           "Capacidad = mayor tasa de respuestas exitosas en un nivel con menos de 1 % de error.")
    save(fig, "r1_lb_escalabilidad.png")


def cpu_by_component(d):
    """{componente: (cpu prom, cpu máx)} en milicores, de top-resumen.txt."""
    p = d / "top-resumen.txt"
    out = {}
    for line_ in p.read_text().splitlines()[1:] if p.exists() else []:
        parts = line_.split()
        if len(parts) == 3:
            out[parts[0]] = (float(parts[1]), float(parts[2]))
    return out


def rd1_cpu(raw1):
    comps = ["agr-proxy-rp", "agr-gateway-or", "agr-election-lo", "agr-elections-db", "agr-results-lo", "agr-results-db"]
    data = {}
    for n, items in raw1.items():
        cpus = [cpu_by_component(d) for _, d in items]
        cpus = [c for c in cpus if c]
        if cpus:
            data[n] = {c: statistics.mean(x.get(c, (0, 0))[0] for x in cpus) for c in comps}
    if not data:
        return
    fig, ax = plt.subplots(figsize=(11, 5))
    fig.subplots_adjust(left=0.08, right=0.97, top=0.80, bottom=0.2)
    width = 0.8 / len(data)
    for i, (n, vals) in enumerate(data.items()):
        xs = [j + (i - (len(data) - 1) / 2) * width for j in range(len(comps))]
        ax.bar(xs, [vals[c] for c in comps], width * 0.92, color=REPLICA_COLORS.get(n, INK),
               label=f"{n} réplica{'s' if n > 1 else ''}")
    ax.set_xticks(range(len(comps)))
    ax.set_xticklabels(comps, rotation=12)
    style(ax, "CPU promedio con la carga de lectura (suma de las réplicas de cada componente)", "milicores")
    ax.legend(frameon=False)
    header(fig, "Rendimiento 1 · ¿Dónde queda el cuello de botella?", "kubectl top pods cada 5 s durante la corrida (metrics-server de k3s).")
    save(fig, "r1_lb_cpu.png")


# ---------------------------------------------------------------- R2 · Cache-Aside
def cache_chart(groups, cpu):
    if not groups:
        return
    fig, (a, b, c) = plt.subplots(1, 3, figsize=(16, 5.2), gridspec_kw={"width_ratios": [1.2, 1.2, 0.8]})
    fig.subplots_adjust(left=0.05, right=0.97, top=0.80, bottom=0.17, wspace=0.3)
    colors = {"off": MUTED, "on": AQUA}
    names = {"off": "caché apagada", "on": "caché encendida"}
    vus = sorted({lv["vus"] for lvls in groups.values() for lv in lvls})
    for st, lvls in groups.items():
        x = [lv["vus"] for lv in lvls]
        y = [lv["rps"] * (1 - lv["error_rate"]) for lv in lvls]
        line(a, x, y, colors[st], names[st])
        p95 = [lv["p95_ms"] for lv in lvls]
        line(b, x, p95, colors[st], names[st])
        k = knee(x, y, [lv["error_rate"] for lv in lvls], p95)
        if k is not None:
            mark_knee(a, x, y, k, colors[st] if st == "on" else INK2, ("cache", st), f"{y[k]:.0f} req/s", "req/s")
            mark_knee(b, x, p95, k, colors[st] if st == "on" else INK2, 0, "", "ms")
        b.annotate(fmt_ms(p95[-1]), (x[-1], p95[-1]), textcoords="offset points", xytext=(6, 0), fontsize=8.5, color=INK2, va="center")
    style(a, "Respuestas correctas por segundo", "respuestas OK / s")
    style(b, "Latencia p95", "p95 (ms)")
    for ax in (a, b):
        vus_axis(ax, vus)
        ax.set_ylim(bottom=0)
    a.legend(frameon=False, loc="upper left")
    sts = [st for st in ("off", "on") if st in cpu]
    c.bar([names[st] for st in sts], [cpu[st] for st in sts], color=[colors[st] for st in sts], width=0.6)
    for i, st in enumerate(sts):
        c.annotate(f"{cpu[st]:.0f} m", (i, cpu[st]), textcoords="offset points", xytext=(0, 4), ha="center", fontsize=9, color=INK2)
    style(c, "CPU promedio de agr-elections-db", "milicores")
    header(fig, "Rendimiento 2 · Cache-Aside en agr-election-lo (3 réplicas del gateway y de election)",
           "Anillo: rodilla (mismo criterio que en R1). Carga de lectura (R1 del P3). CACHE_ENABLED cambiado con kubectl set env, "
           "sin reconstruir la imagen. Fuente: p4/perf/results/")
    save(fig, "r2_cache.png")


# ---------------------------------------------------------------- R5 (confiabilidad)
def r5_chart(label, d):
    cfg = config(d)
    t0 = int(cfg.get("k6_inicio", "0") or 0)
    reqs, _ = requests_csv(d)
    if not reqs or not t0:
        return None
    per = defaultdict(lambda: [0, 0])
    for ts, status in reqs:
        per[ts - t0][0] += 1
        if status == 0 or status >= 500:
            per[ts - t0][1] += 1
    xs = list(range(0, max(per) + 1))
    ok = [per[x][0] - per[x][1] for x in xs]
    bad = [per[x][1] for x in xs]
    fig, ax = plt.subplots(figsize=(12, 4.8))
    fig.subplots_adjust(left=0.07, right=0.97, top=0.80, bottom=0.17)
    ax.fill_between(xs, ok, step="mid", color=BLUE, alpha=0.35, lw=0, label="respuestas correctas / s")
    ax.bar(xs, bad, width=1, color=RED, label="errores / s (5xx, timeout, conexión)")
    events = []
    for line_ in (d / "eventos.txt").read_text().splitlines() if (d / "eventos.txt").exists() else []:
        ts, _, text = line_.partition(" ")
        events.append((int(ts) - t0, text))
        ax.axvline(int(ts) - t0, color=INK, linewidth=1, linestyle="--")
        ax.annotate(text, (int(ts) - t0, max(ok) * 0.95), rotation=90, fontsize=8, color=INK2, ha="right", va="top")
    style(ax, "Peticiones por segundo durante la falla", "peticiones / s", "segundos desde el inicio de k6")
    ax.legend(frameon=False, loc="lower left")
    s = summary(d)
    header(fig, f"{label} · carga constante con r5-steady.js ({s.get('vus')} usuarios)",
           f"Errores vistos por el usuario: {s.get('user_errors')} ({100 * s.get('user_error_rate', 0):.2f} %). Marcas: p4/perf/mark.sh.")
    save(fig, f"r5_{label}.png")
    err_s = [x for x in xs if per[x][1] > 0]
    return {"run": d.name, "errores": sum(bad), "total": len(reqs), "segundos_con_error": len(err_s),
            "primer_error_s": err_s[0] if err_s else None, "ultimo_error_s": err_s[-1] if err_s else None, "eventos": events}


# ---------------------------------------------------------------- RESUMEN.md
def table(rows, head):
    out = ["| " + " | ".join(head) + " |", "|" + "|".join("---:" if i else "---" for i in range(len(head))) + "|"]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


LEVEL_SECONDS = 30


def main():
    global LEVEL_SECONDS
    all_runs = runs()
    if not all_runs:
        print(f"No hay corridas en {RESULTS}")
        return
    md = ["# Resultados de las pruebas de rendimiento del P4", "",
          "Generado por `p4/perf/make_charts.py` a partir de `p4/perf/results/`. No se edita a mano.", ""]

    raw1, raw2 = group_repeats(all_runs, "lectura"), group_repeats(all_runs, "voto")
    rawf1 = group_repeats(all_runs, "lectura", fijo=True)
    rawc = group_cache(all_runs)
    any_run = next(iter((raw1 or raw2 or rawc or {0: [None]}).values()))[0]
    if any_run:
        m = re.search(r"LEVEL_DURATION=(\d+)s", config(any_run[1]).get("variables", ""))
        LEVEL_SECONDS = int(m.group(1)) if m else 30
    g1 = {n: mean_levels([summary(d) for _, d in items]) for n, items in raw1.items()}
    g2 = {n: mean_levels([summary(d) for _, d in items]) for n, items in raw2.items()}
    gc = {st: mean_levels([summary(d) for _, d in items]) for st, items in rawc.items()}
    f1 = {n: mean_levels([summary(d) for _, d in items]) for n, items in rawf1.items()}
    rd1_chart(g1, "Lectura", "r1_lb_lectura.png", "Rendimiento 1 · Load Balancer con la carga de lectura (R1 del P3)", None, "rps",
              "respuestas OK / s", fijo=f1)
    rd1_chart(g2, "Login y voto", "r1_lb_voto.png", "Rendimiento 1 · Load Balancer con la carga de voto (R2 del P3)", "POST /votes",
              "votes", "votos aceptados / s")
    rd1_scaling(g1, g2, f1)
    rd1_cpu(raw1)
    cpu_db = {st: statistics.mean(cpu_by_component(d).get("agr-elections-db", (0, 0))[0] for _, d in items) for st, items in rawc.items()}
    cache_chart(gc, cpu_db)
    for title, x, y, unit in KNEES:
        if unit != "ms":
            print(f"rodilla: {title:45} {x:g} usuarios · {y:.1f} {unit}")

    for test, groups, raw in (("carga de lectura", g1, raw1), ("carga de login y voto", g2, raw2)):
        if not groups:
            continue
        md += [f"## Línea base y Rendimiento 1 · Load Balancer · {test}", ""]
        rows, warn = [], []
        for n, lvls in groups.items():
            for lv in lvls:
                rows.append([f"{n}", lv["vus"], f"{lv['rps']:.1f}", f"{lv['p50_ms']:.1f}", f"{lv['p95_ms']:.1f}",
                             f"{lv['p99_ms']:.1f}", f"{100 * lv['error_rate']:.2f}", lv["n"], f"{100 * lv['spread_rps']:.1f}"])
                if lv["n"] > 1 and lv["spread_rps"] > 0.10:
                    warn.append(f"{n} réplica(s), {lv['vus']} VUs: las repeticiones difieren {100 * lv['spread_rps']:.0f} % en req/s")
        md += [table(rows, ["réplicas", "VUs", "req/s", "p50 ms", "p95 ms", "p99 ms", "error %", "repeticiones", "variación req/s %"]), ""]
        caps = {n: capacity(lv) for n, lv in groups.items()}
        base = caps[min(caps)]
        md += ["Capacidad máxima (req/s exitosas en un nivel con < 1 % de error): " +
               ", ".join(f"{n} réplica(s) = {c:.0f} req/s (×{c / base:.2f})" for n, c in caps.items()), ""]
        if warn:
            md += ["**Repetir (diferencia > 10 %, PLAN_P4 §6):** " + "; ".join(warn), ""]
        md += ["Corridas: " + ", ".join(f"`{d.name}`" for items in raw.values() for _, d in items), ""]

    if f1:
        md += ["## Línea base con agr-election-lo fijo en agora-control · carga de lectura", "",
               "En las corridas de 1 réplica de la tabla anterior Kubernetes puso el pod de agr-election-lo en agora-worker "
               "(4 hilos). Estas corridas repiten la línea base con el pod fijo en agora-control (12 hilos, nodeSelector) para "
               "comparar el Load Balancer contra el mejor caso de 1 réplica.", ""]
        rows = []
        for n, lvls in f1.items():
            for lv in lvls:
                rows.append([f"{n} (agora-control)", lv["vus"], f"{lv['rps']:.1f}", f"{lv['p50_ms']:.1f}", f"{lv['p95_ms']:.1f}",
                             f"{lv['p99_ms']:.1f}", f"{100 * lv['error_rate']:.2f}", lv["n"], f"{100 * lv['spread_rps']:.1f}"])
        md += [table(rows, ["réplicas", "VUs", "req/s", "p50 ms", "p95 ms", "p99 ms", "error %", "repeticiones", "variación req/s %"]), ""]
        if 1 in f1 and g1:
            cf = capacity(f1[1])
            md += [f"Capacidad máxima con 1 réplica en agora-control = {cf:.0f} req/s. Frente a ella: " +
                   ", ".join(f"{n} réplica(s) = {capacity(lv):.0f} req/s (×{capacity(lv) / cf:.2f})" for n, lv in g1.items()), ""]
        md += ["Corridas: " + ", ".join(f"`{d.name}`" for items in rawf1.values() for _, d in items), ""]

    for n, items in raw1.items():
        reparto = [d / "reparto.txt" for _, d in items if (d / "reparto.txt").exists()]
        if reparto:
            md += [f"### Reparto por réplica con {n} réplicas (lectura, `{reparto[-1].parent.name}`)", "", "```text",
                   reparto[-1].read_text().strip(), "```", ""]

    if gc:
        md += ["## Rendimiento 2 · Cache-Aside (3 réplicas, carga de lectura)", ""]
        rows = []
        for st, lvls in gc.items():
            for lv in lvls:
                rows.append([st, lv["vus"], f"{lv['rps']:.1f}", f"{lv['p50_ms']:.1f}", f"{lv['p95_ms']:.1f}",
                             f"{lv['p99_ms']:.1f}", f"{100 * lv['error_rate']:.2f}", lv["n"], f"{100 * lv['spread_rps']:.1f}"])
        md += [table(rows, ["caché", "VUs", "req/s", "p50 ms", "p95 ms", "p99 ms", "error %", "repeticiones", "variación req/s %"]), ""]
        caps = {st: capacity(lv) for st, lv in gc.items()}
        md += ["Capacidad máxima: " + ", ".join(f"caché {st} = {c:.0f} req/s" for st, c in caps.items()) +
               (f" (×{caps['on'] / caps['off']:.2f} con la caché)" if "on" in caps and "off" in caps and caps["off"] else ""), ""]
        for st, items in rawc.items():
            counts = [cache_counts(d) for _, d in items]
            counts = [c for c in counts if c]
            if counts:
                h, m_ = sum(c[0] for c in counts), sum(c[1] for c in counts)
                md += [f"- Caché {st}: {h} HIT y {m_} MISS en agr-cache-db → tasa de HIT "
                       f"{(100 * h / (h + m_)) if h + m_ else 0:.1f} %."]
        md += [f"- CPU promedio de agr-elections-db: " + ", ".join(f"caché {st} = {v:.0f} m" for st, v in cpu_db.items()), ""]
        md += ["Corridas: " + ", ".join(f"`{d.name}`" for items in rawc.values() for _, d in items), ""]

    r5 = [(label, d) for label, d in all_runs.items() if "steady" in config(d).get("script", "")]
    if r5:
        md += ["## R5 · Carga constante para confiabilidad", ""]
        rows = []
        for label, d in r5:
            res = r5_chart(label, d)
            s = summary(d)
            if res:
                rows.append([label, s.get("vus"), s.get("duration"), res["total"], res["errores"],
                             f"{100 * res['errores'] / max(1, res['total']):.2f}", res["segundos_con_error"],
                             "; ".join(f"{t} s: {e}" for t, e in res["eventos"]) or "—"])
        md += [table(rows, ["corrida", "VUs", "duración", "peticiones", "errores", "error %", "segundos con error", "eventos"]), ""]

    (RESULTS / "RESUMEN.md").write_text("\n".join(md) + "\n")
    print("resumen:", RESULTS / "RESUMEN.md")


if __name__ == "__main__":
    main()
