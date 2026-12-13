"""p4/perf · CPU y RAM de los dos nodos durante las pruebas (results/nodos/nodos.csv, de nodos.sh).

Marca en el eje de tiempo cada corrida de k6 (k6_inicio y k6_fin de su config.txt), para ver qué hacía cada nodo en
cada configuración. Genera charts/nodos_cpu_ram.png y results/nodos/RESUMEN_NODOS.md (CPU y RAM promedio y máxima de
cada nodo en cada corrida).

    .venv/bin/python p4/perf/chart_nodos.py
"""
import csv
import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt

PERF = Path(__file__).resolve().parent
RESULTS = PERF / "results"
CHARTS = PERF / "charts"
COLORS = {"agora-control": "#2a6fdb", "agora-worker": "#e07b00"}


def load_nodes():
    rows = defaultdict(list)
    with open(RESULTS / "nodos" / "nodos.csv") as f:
        for r in csv.DictReader(f):
            try:
                rows[r["node"]].append((datetime.fromisoformat(r["timestamp"]), float(r["cpu_m"]), float(r["mem_mib"]),
                                        int(r["agora_pods"]), float(r["cpu_pct"])))
            except ValueError:
                continue
    return rows


def load_runs():
    runs = []
    for d in sorted(RESULTS.glob("2*_*")):
        cfg = d / "config.txt"
        if not cfg.exists():
            continue
        txt = cfg.read_text()
        a = re.search(r"k6_inicio:\s*(\d+)", txt)
        b = re.search(r"k6_fin:\s*(\d+)", txt)
        if a and b:
            label = d.name.split("_", 1)[1]
            runs.append((label, datetime.fromtimestamp(int(a[1])).astimezone(), datetime.fromtimestamp(int(b[1])).astimezone()))
    return runs


def main():
    nodes = load_nodes()
    runs = load_runs()
    CHARTS.mkdir(exist_ok=True)

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(15, 7.5), sharex=True)
    fig.subplots_adjust(left=0.06, right=0.98, top=0.88, bottom=0.12, hspace=0.12)
    for n, pts in sorted(nodes.items()):
        t = [p[0] for p in pts]
        ax1.plot(t, [p[4] for p in pts], color=COLORS.get(n), lw=1.2, label=n)
        ax2.plot(t, [p[2] / 1024 for p in pts], color=COLORS.get(n), lw=1.2, label=n)
    shade = {"base": "#dddddd", "lb": "#cfe3ff", "cache": "#d8f2d0"}
    for label, a, b in runs:
        fase = label.split("_")[0]
        for ax in (ax1, ax2):
            ax.axvspan(a, b, color=shade.get(fase, "#eeeeee"), alpha=0.6, lw=0)
        short = label.replace("lectura-", "L ").replace("voto-", "V ").replace("-run", " r")
        ax1.annotate(short, xy=(a, 1.0), xycoords=("data", "axes fraction"), rotation=90, fontsize=6.5,
                     va="top", ha="right", color="#444")
    ax1.set_ylabel("CPU (% del nodo)")
    ax1.set_ylim(0, 105)
    ax2.set_ylabel("RAM (GiB)")
    for ax in (ax1, ax2):
        ax.grid(alpha=0.3)
        ax.legend(loc="upper right", fontsize=8)
    tz = next(iter(nodes.values()))[0][0].tzinfo
    ax2.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M", tz=tz))
    fig.suptitle("CPU y RAM de cada nodo durante las pruebas (kubectl top nodes cada 5 s, hora local)", fontsize=12, x=0.06, ha="left")
    fig.text(0.06, 0.905, "Gris: línea base · azul: R1 Load Balancer · verde: R2 Cache-Aside. L = carga de lectura, "
             "V = carga de voto, r = repetición. agora-control: 12 hilos; agora-worker: 4 hilos.", fontsize=8.5, color="#555")
    fig.savefig(CHARTS / "nodos_cpu_ram.png", dpi=150)
    print("gráfica:", CHARTS / "nodos_cpu_ram.png")

    md = ["# CPU y RAM de cada nodo por corrida", "",
          "Fuente: `results/nodos/nodos.csv` (`p4/perf/nodos.sh`, `kubectl top nodes` cada 5 s). Pods = pods de AGORA "
          "en el nodo durante la corrida.", "",
          "| Corrida | Nodo | CPU prom. (núcleos) | CPU máx. (núcleos) | CPU máx. (% del nodo) | RAM prom. (GiB) | Pods |", "|---|---|---:|---:|---:|---:|---:|"]
    for label, a, b in runs:
        for n, pts in sorted(nodes.items()):
            sel = [p for p in pts if a <= p[0] <= b]
            if not sel:
                continue
            cpu = [p[1] / 1000 for p in sel]
            md.append(f"| {label} | {n} | {sum(cpu) / len(cpu):.2f} | {max(cpu):.2f} | {max(p[4] for p in sel):.0f} % | "
                      f"{sum(p[2] for p in sel) / len(sel) / 1024:.1f} | {max(p[3] for p in sel)} |")
    (RESULTS / "nodos" / "RESUMEN_NODOS.md").write_text("\n".join(md) + "\n")
    print("resumen:", RESULTS / "nodos" / "RESUMEN_NODOS.md")


if __name__ == "__main__":
    main()
