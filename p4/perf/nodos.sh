#!/usr/bin/env bash
# p4/perf/nodos.sh · CPU y RAM de cada nodo del clúster (metrics-server) cada INTERVAL s, durante las pruebas.
#
#   p4/perf/nodos.sh [salida.csv]      (Ctrl+C o kill para terminar)
#
# Complementa a monitor-nodo.sh (que corre en cada equipo, sin kubectl): este corre en el equipo con kubeconfig y
# registra los dos nodos a la vez, más cuántos pods de AGORA hay en cada uno.
set -uo pipefail
OUT=${1:-p4/perf/results/nodos/nodos.csv}
INTERVAL=${INTERVAL:-5}
read -ra KC <<<"${KUBECTL:-kubectl}"
mkdir -p "$(dirname "$OUT")"
[[ -s $OUT ]] || echo "timestamp,node,cpu_m,cpu_pct,mem_mib,mem_pct,agora_pods" >"$OUT"
while :; do
  ts=$(date -Iseconds)
  pods=$("${KC[@]}" -n agora get pods --field-selector=status.phase=Running -o jsonpath='{range .items[*]}{.spec.nodeName}{"\n"}{end}' 2>/dev/null | sort | uniq -c)
  "${KC[@]}" top nodes --no-headers 2>/dev/null | while read -r n c cp m mp; do
    np=$(awk -v n="$n" '$2==n{print $1}' <<<"$pods")
    echo "$ts,$n,${c%m},${cp%\%},${m%Mi},${mp%\%},${np:-0}"
  done >>"$OUT"
  sleep "$INTERVAL"
done
