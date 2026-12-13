"""Capturas de terminal de las pruebas de rendimiento (R1 y R2), ejecutadas en vivo en este equipo.

Uso (desde la raíz del repo, con kubectl apuntando al clúster k3s de agora-control y agora-worker):
    .venv/bin/python p4/evidencias/capturar.py            # todas
    .venv/bin/python p4/evidencias/capturar.py cache      # solo las nombradas

Cada captura ejecuta de verdad sus comandos con bash en la raíz del repo y guarda dos archivos en
p4/evidencias/rendimiento/: E-<id>_<tema>.txt (la salida tal cual, con fecha, usuario y equipo) y E-<id>_<tema>.png
(la misma sesión dibujada como terminal de Linux con txt_a_png.render). Los comandos sobre p4/perf/results/ leen lo que
guardaron run.sh y run-all.sh durante las pruebas; los de kubectl consultan el clúster en ese momento. Nada se escribe
a mano: si un comando falla, su error queda en la captura.
"""
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from txt_a_png import HOST, USER, render  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "p4" / "evidencias" / "rendimiento"
R = "p4/perf/results"

CAPTURAS = {
    "cluster": ("E-R1_cluster", "R1 · Los dos equipos del clúster y dónde quedó cada réplica", [
        "kubectl get nodes -o custom-columns='NODO:.metadata.name,IP:.status.addresses[0].address,"
        "SO:.status.nodeInfo.osImage,K3S:.status.nodeInfo.kubeletVersion,CPU:.status.capacity.cpu'",
        "kubectl top nodes",
        "kubectl -n agora get pods -l 'app in (agr-proxy-rp,agr-gateway-or,agr-election-lo)' -o custom-columns="
        "'POD:.metadata.name,NODO:.spec.nodeName,IP:.status.podIP,LISTO:.status.containerStatuses[0].ready'",
    ], [r"^agora-worker", r"agora-worker\s"]),
    "endpoints": ("E-R1_endpoints", "R1 · Service headless del gateway: una IP por pod y least_conn en el proxy", [
        "kubectl -n agora get endpointslices -l kubernetes.io/service-name=agr-gateway-or-headless",
        "kubectl -n agora exec deploy/agr-proxy-rp -- nslookup agr-gateway-or-headless.agora.svc.cluster.local",
        "kubectl -n agora exec deploy/agr-proxy-rp -- grep -A5 'upstream agr_gateway' /etc/nginx/nginx.conf",
        "kubectl -n agora exec deploy/agr-proxy-rp -- grep '^ *resolver' /etc/nginx/nginx.conf",
    ], [r"least_conn", r"resolve;", r"valid=5s", r"^Address: 10\.42"]),
    "k6_lectura": ("E-R1_k6_lectura", "R1 · k6 con la carga de lectura: línea base frente a 2 y 3 réplicas", [
        f"grep -E '^(script|base_url|inicio|k6|equipo k6)' {R}/20261213T131526_lb_lectura-3x-run1/config.txt",
        f"for r in base_lectura-1x-run1 base_lectura-1xc-run2 lb_lectura-2x-run1 lb_lectura-3x-run1; do "
        f"head -7 {R}/*_$r/summary.txt; echo; done",
    ], [r"^ 500 "]),
    "k6_voto": ("E-R1_k6_voto", "R1 · k6 con la carga de login y voto: 1, 2 y 3 réplicas", [
        f"for r in base_voto-1x-run1 lb_voto-2x-run1 lb_voto-3x-run1; do head -7 {R}/*_$r/summary.txt; echo; done",
    ], [r"^ 100 "]),
    "reparto": ("E-R1_reparto", "R1 · Reparto de least_conn entre 3 réplicas del gateway (log del proxy)", [
        f"for d in {R}/*_lb_lectura-3x-run*; do echo \"== ${{d##*/}}\"; "
        "grep -E '^(Peticiones al|Réplica|agr-gateway-or-|Rango)' $d/reparto.txt; done",
    ], [r"CUMPLE"]),
    "cache": ("E-R2_cache", "R2 · Cache-Aside: HIT y MISS en vivo, contadores y efecto en la carga de lectura", [
        "kubectl -n agora get deploy agr-election-lo -o "
        "jsonpath='CACHE_ENABLED={.spec.template.spec.containers[0].env[?(@.name==\"CACHE_ENABLED\")].value}{\"\\n\"}'",
        "sleep 6; for i in 1 2 3; do kubectl -n agora exec deploy/agr-gateway-or -- "
        "wget -S -q -O /dev/null http://agr-election-lo:8000/elections 2>&1 | grep -i x-cache; done",
        f"for r in off-run1 on-run1 on-run2 on-run3; do echo \"== cache_lectura-$r\"; tail -2 {R}/*_cache_lectura-$r/cache.txt; done",
        f"grep -hE '^(#|VUs| 500 |1000 )' {R}/*_cache_lectura-off-run1/summary.txt {R}/*_cache_lectura-on-run1/summary.txt",
    ], [r"x-cache: (HIT|MISS)", r"^ 500 "]),
}


def capturar(key):
    name, title, cmds, marks = CAPTURAS[key]
    lines = []
    for cmd in cmds:
        res = subprocess.run(["bash", "-c", cmd], cwd=ROOT, capture_output=True, text=True, timeout=120)
        lines.append(f"$ {cmd}")
        lines += (res.stdout + res.stderr).rstrip("\n").split("\n")
    stamp = datetime.now().astimezone().isoformat(timespec="seconds")
    (OUT / f"{name}.txt").write_text(f"# {title} · {stamp} · {USER}@{HOST}\n\n" + "\n".join(lines) + "\n", encoding="utf-8")
    hi = [l for l in lines if not l.startswith("$ ") and any(re.search(m, l) for m in marks)]
    render(lines, OUT / f"{name}.png", highlight=hi)


if __name__ == "__main__":
    for k in sys.argv[1:] or CAPTURAS:
        capturar(k)
