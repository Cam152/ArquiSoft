#!/usr/bin/env bash
# p4/perf/run-all.sh · pruebas de rendimiento del P4 de punta a punta (PLAN_P4 §6) y gráficas.
#
#   p4/perf/run-all.sh [fases]        desde la raíz del repo; fases: base lb cache (por defecto las tres)
#
# Fases (tabla del PLAN_P4 §6):
#   base   Línea base: 1 réplica del gateway y de agr-election-lo, sin caché. Carga de lectura (R1 del P3, 50 a 1500
#          usuarios) y de voto (R2 del P3, login y voto, 10 a 200 usuarios).               -> base_lectura-1x, base_voto-1x
#   lb     Rendimiento 1 · Load Balancer: 2 y 3 réplicas del gateway Y de agr-election-lo, sin caché, con las mismas
#          dos cargas (la de 1 réplica es la línea base). Guarda el reparto por réplica del log del proxy
#          (p4/rd1/reparto-por-replica.sh, columna $upstream_addr).                         -> lb_lectura-2x, lb_voto-3x, ...
#   cache  Rendimiento 2 · Cache-Aside: 3 réplicas, CACHE_ENABLED apagada y encendida, carga de lectura. Guarda la
#          tasa de HIT (cache.txt) y la CPU de agr-elections-db (top-pods.csv).            -> cache_lectura-off, -on
# Cada corrida se hace REPEAT veces (2): "cada corrida importante se hace dos veces" (§6). make_charts.py marca las
# que difieren en más del 10 % para hacer una tercera.
#
# Antes de empezar: sistema desplegado (kubectl apply -k k8s/), metrics-server respondiendo (kubectl top nodes), una
# elección abierta con candidatos y k6 en la máquina de siempre, por cable. Ventana de pruebas: nadie despliega.
# Al terminar (también si falla) deja el clúster como estaba: 2 réplicas del gateway, 3 de election, caché encendida
# y el límite de login de S4 original.
#
# Variables: BASE_URL (por defecto https://<IP del Service LoadBalancer del proxy>/api), KUBECTL, NS, REPEAT (2),
#            R1_LEVELS (50,200,500,1000,1500), R2_LEVELS (10,25,50,100,200), LEVEL_DURATION (30s), VOTERS (40000),
#            LB_REPLICAS ("2 3"), SETTLE (30).
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/../.." && pwd); cd "$ROOT"
PERF=p4/perf
NS=${NS:-agora}
read -ra KC <<<"${KUBECTL:-kubectl}"
k() { "${KC[@]}" -n "$NS" "$@"; }
REPEAT=${REPEAT:-2}
R1_LEVELS=${R1_LEVELS:-50,200,500,1000,1500}
R2_LEVELS=${R2_LEVELS:-10,25,50,100,200}
LEVEL_DURATION=${LEVEL_DURATION:-30s}
VOTERS=${VOTERS:-40000}
LB_REPLICAS=${LB_REPLICAS:-2 3}
SETTLE=${SETTLE:-30}
PHASES=${*:-base lb cache}

# r2-write.js le da a cada VU un bloque de ITER_CAP (200) votantes: con menos votantes sembrados la prueba de voto se
# aborta a mitad ("Se acabaron los votantes sembrados"). Se revisa antes de empezar.
max_vus=$(tr ',' '\n' <<<"$R2_LEVELS" | sort -n | tail -1)
if (( VOTERS < max_vus * ${ITER_CAP:-200} )); then
  echo "VOTERS=$VOTERS no alcanza para $max_vus VUs de voto: hacen falta al menos $((max_vus * ${ITER_CAP:-200})) (VUs × ITER_CAP)." >&2
  exit 2
fi

if [[ -z "${BASE_URL:-}" ]]; then
  ip=$(k get svc agr-proxy-rp -o jsonpath='{.status.loadBalancer.ingress[0].ip}' 2>/dev/null || true)
  [[ -n "$ip" ]] || ip=$("${KC[@]}" get nodes -o jsonpath='{.items[0].status.addresses[?(@.type=="InternalIP")].address}')
  BASE_URL="https://$ip/api"
fi
echo "== AGORA P4 · pruebas de rendimiento contra $BASE_URL (fases: $PHASES, $REPEAT repeticiones)"
"${KC[@]}" top nodes >/dev/null || { echo "metrics-server no responde (kubectl top nodes): la CPU por componente lo necesita" >&2; exit 1; }

settle() { echo ">> Pausa de $SETTLE s para que el sistema se estabilice"; sleep "$SETTLE"; }
scale_to() { # scale_to <n>: gateway y election con n réplicas listas
  k scale deploy/agr-gateway-or deploy/agr-election-lo --replicas="$1"
  k rollout status deploy/agr-gateway-or --timeout=240s
  k rollout status deploy/agr-election-lo --timeout=240s
  sleep 10   # el proxy vuelve a resolver el Service headless cada 5 s
}
cache_to() { # cache_to true|false: enciende o apaga la caché sin reconstruir la imagen
  k set env deploy/agr-election-lo CACHE_ENABLED="$1"
  k rollout status deploy/agr-election-lo --timeout=240s
  sleep 10
}

OLD_RATE=$(k get deploy agr-proxy-rp -o jsonpath='{.spec.template.spec.containers[0].env[?(@.name=="LOGIN_RATE")].value}')
OLD_BURST=$(k get deploy agr-proxy-rp -o jsonpath='{.spec.template.spec.containers[0].env[?(@.name=="LOGIN_BURST")].value}')
restore() {
  echo "== Restaurando el clúster: gateway 2, election 3, caché encendida, LOGIN_RATE=$OLD_RATE LOGIN_BURST=$OLD_BURST"
  k scale deploy/agr-gateway-or --replicas=2 || true
  k scale deploy/agr-election-lo --replicas=3 || true
  k set env deploy/agr-election-lo CACHE_ENABLED=true || true
  k set env deploy/agr-proxy-rp LOGIN_RATE="$OLD_RATE" LOGIN_BURST="$OLD_BURST" || true
  k rollout status deploy/agr-proxy-rp --timeout=240s || true
}
trap restore EXIT

KUBECTL="${KC[*]}" NS="$NS" VOTERS="$VOTERS" "$PERF/seed.sh" seed
echo ">> Subiendo el límite de login de S4 solo para la prueba (como en el P3): era $OLD_RATE, burst $OLD_BURST"
k set env deploy/agr-proxy-rp LOGIN_RATE=100000r/s LOGIN_BURST=100000
k rollout status deploy/agr-proxy-rp --timeout=240s

run() { KUBECTL="${KC[*]}" NS="$NS" "$PERF/run.sh" "$@"; }
lectura() { # lectura <etiqueta>
  local t0; t0=$(date +%s)
  run "$1" r1-read.js "$BASE_URL" LEVELS="$R1_LEVELS" LEVEL_DURATION="$LEVEL_DURATION" || true
  if [[ $(k get deploy agr-gateway-or -o jsonpath='{.spec.replicas}') -gt 1 && -f p4/rd1/reparto-por-replica.sh ]]; then
    SINCE="$(($(date +%s) - t0 + 5))s" bash p4/rd1/reparto-por-replica.sh >"$PERF/results/ultima/reparto.txt" 2>&1 || true
  fi
}
voto() { # voto <etiqueta>
  KUBECTL="${KC[*]}" NS="$NS" "$PERF/seed.sh" reset
  settle
  run "$1" r2-write.js "$BASE_URL" LEVELS="$R2_LEVELS" LEVEL_DURATION="$LEVEL_DURATION" VOTERS="$VOTERS" || true
}

# ---- Línea base y Rendimiento 1 · Load Balancer (sin caché) ----------------------------
configs=()
[[ " $PHASES " == *" base "* ]] && configs+=("base:1")
if [[ " $PHASES " == *" lb "* ]]; then for n in $LB_REPLICAS; do configs+=("lb:$n"); done; fi
if [[ ${#configs[@]} -gt 0 ]]; then
  cache_to false
  for c in "${configs[@]}"; do
    prueba=${c%%:*} n=${c##*:}
    echo "== ${prueba} · $n réplica(s) del gateway y de agr-election-lo, sin caché =="
    scale_to "$n"
    for rep in $(seq 1 "$REPEAT"); do
      settle; lectura "${prueba}_lectura-${n}x-run${rep}"
      voto "${prueba}_voto-${n}x-run${rep}"
    done
  done
fi

# ---- Rendimiento 2 · Cache-Aside (3 réplicas, caché apagada y encendida) -----------------
if [[ " $PHASES " == *" cache "* ]]; then
  scale_to 3
  for estado in off on; do
    echo "== cache · 3 réplicas, CACHE_ENABLED=$estado =="
    cache_to "$([[ $estado == on ]] && echo true || echo false)"
    for rep in $(seq 1 "$REPEAT"); do
      settle; lectura "cache_lectura-${estado}-run${rep}"
    done
  done
fi

# ---- Gráficas ------------------------------------------------------------------------------
PY=python3; [[ -x .venv/bin/python ]] && PY=.venv/bin/python
"$PY" "$PERF/make_charts.py" || echo "make_charts.py falló: pip install matplotlib y corra $PY $PERF/make_charts.py"
