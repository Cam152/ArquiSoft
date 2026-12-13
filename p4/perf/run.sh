#!/usr/bin/env bash
# p4/perf/run.sh · ejecuta UNA prueba de k6 contra AGORA en k3s y guarda la corrida con su configuración.
#
#   p4/perf/run.sh <etiqueta> <script.js> <BASE_URL> [VAR=valor ...]
#
# Ejemplos (desde la raíz del repo, con kubectl apuntando al clúster):
#   p4/perf/run.sh base_lectura-1x       r1-read.js   https://192.168.1.10/api
#   p4/perf/run.sh lb_voto-3x            r2-write.js  https://192.168.1.10/api LEVELS=10,50,100
#   p4/perf/run.sh cache_lectura-on      r1-read.js   https://192.168.1.10/api
#   p4/perf/run.sh c3_nodo               r5-steady.js https://192.168.1.10/api DURATION=5m
# Etiqueta = <prueba>_<config> (PLAN_P4 §6: results/<fecha>_<prueba>_<config>/).
#
# Guarda en p4/perf/results/<AAAAMMDDTHHMMSS>_<etiqueta>/ (PLAN_P4 §6: una gráfica nunca obliga a repetir una corrida):
#   config.txt               fecha, commit, script, BASE_URL, variables, imagen de k6 y nodos del clúster
#   pods-antes.txt/-despues  kubectl get pods -o wide (en qué nodo quedó cada réplica)
#   deploy-antes.txt         réplicas e imágenes de cada Deployment y el límite de login del proxy
#   summary.txt/.json        resumen de k6 (lo lee make_charts.py)
#   k6.log                   salida completa de k6
#   top-pods.csv             CPU (milicores) y memoria (MiB) de cada pod, cada SAMPLE s (metrics-server de k3s)
#   replicas.csv             réplicas listas de cada Deployment, cada SAMPLE s
#   requests.csv.gz          cada petición con su hora (solo r5-steady, o con CSV=1)
#   cache.txt                contadores de agr-cache-db (HIT y MISS) antes y después, y CACHE_ENABLED de election
#   eventos.txt              marcas de tiempo de p4/perf/mark.sh ("borré el pod X", "apagué el nodo Y")
#
# Variables de este script (las demás pasan a k6):
#   KUBECTL      comando de kubectl (por defecto "kubectl"; en Windows con WSL: KUBECTL="wsl kubectl")
#   NS           namespace (agora)
#   SAMPLE       segundos entre muestras de top y réplicas (5)
#   WATCH_AFTER  segundos que se sigue muestreando cuando k6 termina (0)
#   CSV          1 = guardar cada petición (requests.csv.gz); por defecto solo en r5-steady
#   K6_IMAGE     imagen de k6 (grafana/k6:0.54.0, la del P3). Si k6 está instalado y K6_DOCKER=0, usa ese
#   K6_NETWORK   red del contenedor de k6 (host)
#
# Reglas del PLAN_P4 §6: k6 siempre desde la misma máquina, por cable, y nada más corriendo durante la corrida.
set -euo pipefail

if [[ $# -lt 3 ]]; then
  sed -n '2,35p' "$0"; exit 1
fi
LABEL=$1 SCRIPT=$2 BASE_URL=$3; shift 3
# Las variables propias de este script también se aceptan como VAR=valor después de BASE_URL.
for kv in "$@"; do
  case "$kv" in SAMPLE=* | WATCH_AFTER=* | CSV=* | NS=*) export "${kv?}" ;; esac
done
K6_IMAGE=${K6_IMAGE:-grafana/k6:0.54.0}
NS=${NS:-agora}
SAMPLE=${SAMPLE:-5}
WATCH_AFTER=${WATCH_AFTER:-0}
read -ra KC <<<"${KUBECTL:-kubectl}"
k() { "${KC[@]}" -n "$NS" "$@"; }

PERF_DIR=$(cd "$(dirname "$0")" && pwd)
STAMP=$(date +%Y%m%dT%H%M%S)
OUT="$PERF_DIR/results/${STAMP}_${LABEL}"
mkdir -p "$OUT"; chmod 777 "$OUT"   # k6 corre como usuario sin privilegios dentro del contenedor
ln -sfn "$(basename "$OUT")" "$PERF_DIR/results/ultima"   # mark.sh escribe en la corrida en curso

case "$SCRIPT" in r5-steady.js) CSV=${CSV:-1} ;; *) CSV=${CSV:-0} ;; esac

# ---- Configuración de la corrida ---------------------------------------------
{
  echo "etiqueta:   $LABEL"
  echo "script:     $SCRIPT"
  echo "base_url:   $BASE_URL"
  echo "variables:  $*"
  echo "inicio:     $(date -Iseconds)"
  echo "commit:     $(git -C "$PERF_DIR" rev-parse --short HEAD 2>/dev/null || echo '?') ($(git -C "$PERF_DIR" rev-parse --abbrev-ref HEAD 2>/dev/null || echo '?'))"
  echo "k6:         ${K6_DOCKER:-1} · $K6_IMAGE"
  echo "equipo k6:  $(hostname)"
  echo
  echo "== Nodos"; "${KC[@]}" get nodes -o wide 2>&1 || true
} >"$OUT/config.txt"
k get pods -o wide >"$OUT/pods-antes.txt" 2>&1 || true
{
  k get deploy -o wide 2>&1 || true
  echo; echo "== LOGIN_RATE del proxy (S4)"; k get deploy agr-proxy-rp -o jsonpath='{range .spec.template.spec.containers[0].env[*]}{.name}={.value}{"\n"}{end}' 2>/dev/null | grep -E 'LOGIN_' || true
} >"$OUT/deploy-antes.txt"

# ---- R2 · Cache-Aside: contadores de HIT y MISS de agr-cache-db ----------------------
cache_counters() {
  k exec deploy/agr-cache-db -- sh -c 'redis-cli --no-auth-warning MGET agora:cache:hits agora:cache:misses' 2>/dev/null |
    tr '\n' ' ' | awk '{printf "hits=%s misses=%s", ($1==""?0:$1), ($2==""?0:$2)}'
}
{
  echo "CACHE_ENABLED de agr-election-lo: $(k get deploy agr-election-lo -o jsonpath='{.spec.template.spec.containers[0].env[?(@.name=="CACHE_ENABLED")].value}' 2>/dev/null)"
  echo "antes:   $(cache_counters)"
} >"$OUT/cache.txt"

# ---- Muestreo en segundo plano: CPU por pod y réplicas listas --------------------
echo "timestamp,pod,cpu_m,mem_mib" >"$OUT/top-pods.csv"
echo "timestamp,deployment,ready,desired" >"$OUT/replicas.csv"
: >"$OUT/eventos.txt"
sampler() {
  while :; do
    ts=$(date +%s)
    k top pods --no-headers 2>/dev/null |
      awk -v ts="$ts" '{c=$2; sub(/m$/,"",c); m=$3; v=m+0; if (m ~ /Gi$/) v*=1024; else if (m ~ /Ki$/) v/=1024;
                         printf "%s,%s,%s,%.1f\n", ts, $1, c, v}' >>"$OUT/top-pods.csv"
    k get deploy -o jsonpath='{range .items[*]}{.metadata.name},{.status.readyReplicas},{.spec.replicas}{"\n"}{end}' 2>/dev/null |
      awk -v ts="$ts" -F, 'NF==3 {printf "%s,%s,%s,%s\n", ts, $1, ($2==""?0:$2), $3}' >>"$OUT/replicas.csv"
    sleep "$SAMPLE"
  done
}
sampler &
SAMPLER_PID=$!
trap 'kill $SAMPLER_PID 2>/dev/null || true' EXIT

# ---- k6 ------------------------------------------------------------------------
LOCAL=0; [[ "${K6_DOCKER:-1}" == 0 ]] && LOCAL=1
OUTP=/out; [[ $LOCAL == 1 ]] && OUTP=$OUT      # ruta de la carpeta de la corrida vista por k6
K6_ARGS=(run --quiet)
[[ "$CSV" == 1 ]] && K6_ARGS+=(--out "csv=$OUTP/requests.csv.gz")
ENV_ARGS=(-e "BASE_URL=$BASE_URL" -e "LABEL=$LABEL" -e "OUT_DIR=$OUTP")
for kv in "$@"; do ENV_ARGS+=(-e "$kv"); done

echo ">> $LABEL · $SCRIPT · $BASE_URL $*"
echo ">> Corrida en ${OUT#"$PWD"/}"
echo "k6_inicio: $(date +%s)" >>"$OUT/config.txt"
set +e
if [[ $LOCAL == 1 ]]; then
  (cd "$PERF_DIR" && k6 "${K6_ARGS[@]}" "${ENV_ARGS[@]}" "$SCRIPT") 2>&1 | tee "$OUT/k6.log"
else
  docker run --rm --network "${K6_NETWORK:-host}" --ulimit nofile=65535:65535 \
    -v "$PERF_DIR:/scripts:ro" -v "$OUT:/out" \
    "${ENV_ARGS[@]}" "$K6_IMAGE" "${K6_ARGS[@]}" "/scripts/$SCRIPT" 2>&1 | tee "$OUT/k6.log"
fi
K6_STATUS=${PIPESTATUS[0]}
set -e
echo "k6_fin:    $(date +%s)" >>"$OUT/config.txt"

if [[ "$WATCH_AFTER" -gt 0 ]]; then
  echo ">> k6 terminó; se sigue muestreando $WATCH_AFTER s"
  sleep "$WATCH_AFTER"
fi
kill $SAMPLER_PID 2>/dev/null || true; wait $SAMPLER_PID 2>/dev/null || true
k get pods -o wide >"$OUT/pods-despues.txt" 2>&1 || true
echo "despues: $(cache_counters)" >>"$OUT/cache.txt"

# ---- Resumen de CPU por componente (promedio y máximo de la suma de sus réplicas) --
awk -F, 'NR>1 && $3!="" {
    comp=$2   # Deployment: <nombre>-<hash>-<5 caracteres>; StatefulSet: <nombre>-<n>
    if (!sub(/-[a-z0-9]+-[a-z0-9][a-z0-9][a-z0-9][a-z0-9][a-z0-9]$/,"",comp)) sub(/-[0-9]+$/,"",comp)
    key=$1 SUBSEP comp; s[key]+=$3; seen[comp]=1; ts[$1]=1
  } END {
    for (k in s) { split(k, p, SUBSEP); n[p[2]]++; sum[p[2]]+=s[k]; if (s[k]>mx[p[2]]) mx[p[2]]=s[k] }
    printf "%-22s %14s %14s\n", "componente", "CPU prom (m)", "CPU máx (m)"
    for (c in seen) printf "%-22s %14.0f %14.0f\n", c, sum[c]/n[c], mx[c]
  }' "$OUT/top-pods.csv" | (read -r h; echo "$h"; sort -k3 -nr) >"$OUT/top-resumen.txt"

echo
cat "$OUT/top-resumen.txt"
echo ">> Evidencias en ${OUT#"$PWD"/}"
exit "$K6_STATUS"
