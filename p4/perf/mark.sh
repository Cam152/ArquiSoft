#!/usr/bin/env bash
# p4/perf/mark.sh · anota una falla en la corrida en curso (para las pruebas de confiabilidad con r5-steady.js).
#
#   p4/perf/mark.sh "borro el pod agr-gateway-or-xxxx"         solo anota la hora
#   p4/perf/mark.sh "apago agora-worker" -- <comando>          anota la hora y ejecuta el comando
#
# Escribe "<epoch> <texto>" en results/ultima/eventos.txt; make_charts.py dibuja cada marca como una línea vertical
# sobre la tasa de error por segundo. Así la línea de tiempo de C1, C3 y C4 sale de los datos y no de memoria.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
EV="$HERE/results/ultima/eventos.txt"
[[ -e "$HERE/results/ultima" ]] || { echo "No hay una corrida en curso (results/ultima)" >&2; exit 1; }
TEXT=${1:?texto de la marca}; shift
echo "$(date +%s) $TEXT" >>"$EV"
echo "marcado: $(date +%T) $TEXT -> $EV"
if [[ "${1:-}" == "--" ]]; then shift; "$@"; fi
