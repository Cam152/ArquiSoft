#!/usr/bin/env bash
# CF1 · Replication: verificación en el clúster k3s (namespace agora).
#
# Qué hace:
#   1. Comprueba las réplicas de cada Deployment contra la tabla del README (2 · Hot Spare; 1 results y audit).
#   2. Comprueba que ninguna base ni el broker (StatefulSets) tenga más de una réplica.
#   3. Comprueba el reparto de las réplicas entre nodos (podAntiAffinity).
#   4. Con carga desde dentro del clúster, elimina un pod de agr-gateway-or, agr-election-lo y agr-web-fr y mide
#      las respuestas con error y el tiempo hasta recuperar las réplicas.
#   5. Elimina el pod de agr-results-lo y el de agr-audit-lo (una sola réplica) y mide el tiempo de reemplazo;
#      después comprueba que la cadena de auditoría sigue íntegra (GET /admin/audit/verify).
#
# Requisitos: kubectl apuntando al clúster, AGORA desplegado en el namespace agora y salida a internet de los
# nodos para bajar la imagen curlimages/curl (generador de carga). Se ejecuta desde la raíz del repositorio:
#   bash p4/cf1/verificar-cf1.sh
# Variables opcionales: NS (agora), DURATION (40 s de carga por prueba), CURL_IMAGE.
#
# Cada ejecución crea un archivo de evidencia y cuatro logs con una marca UTC única; no reemplaza resultados previos.
set -uo pipefail

NS="${NS:-agora}"
DURATION="${DURATION:-40}"
CURL_IMAGE="${CURL_IMAGE:-curlimages/curl:8.10.1}"
OUT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RUN_STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
RUN_ID="$RUN_STAMP"
suffix=1
while :; do
  collision=0
  for file in \
    "$OUT_DIR/evidencia_cf1_${RUN_ID}.txt" \
    "$OUT_DIR/carga_agr-gateway-or_${RUN_ID}.log" \
    "$OUT_DIR/carga_agr-election-lo_${RUN_ID}.log" \
    "$OUT_DIR/carga_agr-web-fr_${RUN_ID}.log" \
    "$OUT_DIR/carga_agr-results-lo_${RUN_ID}.log"; do
    if [[ -e "$file" ]]; then collision=1; break; fi
  done
  [[ "$collision" -eq 0 ]] && break
  RUN_ID="${RUN_STAMP}_${suffix}"
  suffix=$((suffix + 1))
done
exec > >(tee "$OUT_DIR/evidencia_cf1_${RUN_ID}.txt") 2>&1

FAIL=0
k() { kubectl -n "$NS" "$@"; }

# Con las NetworkPolicies de S3 (default-deny) los pods de prueba no llegan a nada: se abre un permiso TEMPORAL solo para
# los pods con agora-prueba=carga y se borra al terminar (p4/cf1/netpol-pruebas.yaml). Un pod recién creado tarda unos
# segundos en quedar en las reglas de kube-router; por eso cada pod de prueba espera NETPOL_WAIT s (8) antes de medir.
NETPOL_WAIT="${NETPOL_WAIT:-8}"
NETPOL_PRUEBAS="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/cf1/netpol-pruebas.yaml"
k apply -f "$NETPOL_PRUEBAS" >/dev/null
trap 'k delete -f "$NETPOL_PRUEBAS" --ignore-not-found >/dev/null 2>&1' EXIT
say() { echo; echo "== $* =="; }
check() { local desc="$1"; shift; if "$@"; then echo "OK     $desc"; else echo "FALLA  $desc"; FAIL=$((FAIL + 1)); fi; }

declare -A HOT=( [agr-web-fr]=2 [agr-gateway-or]=2 [agr-auth-lo]=2 [agr-voter-lo]=2 [agr-election-lo]=2 [agr-vote-lo]=2 )
declare -A SINGLE=( [agr-results-lo]=1 [agr-audit-lo]=1 )

echo "CF1 · Replication · $(date -u +%Y-%m-%dT%H:%M:%SZ) · namespace=$NS"
k version --short 2>/dev/null || kubectl version 2>/dev/null | head -n 3

# ---------------------------------------------------------------------------------------------
say "1. Réplicas de los Deployments"
k get deploy -o wide
for d in "${!HOT[@]}"; do
  have="$(k get deploy "$d" -o jsonpath='{.spec.replicas}')"
  ready="$(k get deploy "$d" -o jsonpath='{.status.readyReplicas}')"
  check "$d: $have réplicas (mínimo ${HOT[$d]}, Hot Spare) y $ready listas" \
    test "${have:-0}" -ge "${HOT[$d]}" -a "${ready:-0}" -ge "${HOT[$d]}"
done
for d in "${!SINGLE[@]}"; do
  have="$(k get deploy "$d" -o jsonpath='{.spec.replicas}')"
  strat="$(k get deploy "$d" -o jsonpath='{.spec.strategy.type}')"
  check "$d: exactamente 1 réplica ($have) y estrategia Recreate ($strat)" \
    test "$have" = 1 -a "$strat" = Recreate
done

# ---------------------------------------------------------------------------------------------
say "2. Bases y broker: una sola réplica (no se replican como servicios sin estado)"
k get statefulset -o custom-columns=NOMBRE:.metadata.name,REPLICAS:.spec.replicas
while read -r name reps; do
  [ -z "$name" ] && continue
  check "StatefulSet $name con 1 réplica" test "$reps" = 1
done < <(k get statefulset -o jsonpath='{range .items[*]}{.metadata.name} {.spec.replicas}{"\n"}{end}')

# ---------------------------------------------------------------------------------------------
say "3. Reparto entre nodos (podAntiAffinity)"
NODES="$(kubectl get nodes --no-headers | wc -l)"
kubectl get nodes -o wide
k get pods -l app.kubernetes.io/part-of=agora -o wide
for d in "${!HOT[@]}"; do
  distinct="$(k get pods -l app="$d" --field-selector=status.phase=Running -o jsonpath='{range .items[*]}{.spec.nodeName}{"\n"}{end}' | sort -u | wc -l)"
  if [ "$NODES" -ge 2 ]; then
    check "$d: réplicas en $distinct nodos distintos (clúster de $NODES nodos)" test "$distinct" -ge 2
  else
    echo "AVISO  $d: el clúster tiene un solo nodo; la afinidad es preferida (no obligatoria) y no se puede comprobar el reparto"
  fi
done

# ---------------------------------------------------------------------------------------------
# Carga desde un pod dentro del clúster, a través de los Services (como el tráfico real).
start_load() { # <nombre> <url> <segundos>
  local name="$1" url="$2" secs="$3"
  k delete pod "$name" --ignore-not-found --wait=true >/dev/null
  k run "$name" --restart=Never --labels=agora-prueba=carga --image="$CURL_IMAGE" --command -- sh -c \
    "sleep $NETPOL_WAIT; end=\$(( \$(date +%s) + $secs )); while [ \$(date +%s) -lt \$end ]; do c=\$(curl -s -o /dev/null -w '%{http_code}' --max-time 3 '$url'); echo \"\$(date +%s) \${c:-000}\"; sleep 0.1; done" >/dev/null
}
finish_load() { # <nombre> <archivo> <segundos>
  local name="$1" file="$2" secs="$3"
  k wait --for=jsonpath='{.status.phase}'=Succeeded pod/"$name" --timeout="$((secs + 180))s" >/dev/null 2>&1
  k logs "$name" > "$file" 2>/dev/null
  k delete pod "$name" --wait=false >/dev/null 2>&1
  local total ok
  total="$(wc -l < "$file")"
  ok="$(awk '$2 == 200' "$file" | wc -l)"
  echo "Peticiones: $total · 200: $ok · con error: $((total - ok)) · tasa de error: $(awk -v t="$total" -v o="$ok" 'BEGIN { if (t) printf "%.2f%%", 100 * (t - o) / t; else print "n/d" }')"
  echo "Códigos recibidos (código cantidad):"; awk '{c[$2]++} END {for (k in c) print "  " k, c[k]}' "$file" | sort
}
wait_ready() { # <deployment> <réplicas> -> imprime los segundos hasta tener esas réplicas listas
  local dep="$1" want="$2" start now
  start="$(date +%s)"
  sleep 2 # deja que el controlador registre la baja del pod eliminado
  until [ "$(k get deploy "$dep" -o jsonpath='{.status.readyReplicas}')" = "$want" ]; do
    now="$(date +%s)"; [ $((now - start)) -gt 300 ] && { echo "TIMEOUT"; return 1; }
    sleep 1
  done
  echo $(( $(date +%s) - start ))
}

kill_test() { # <deployment> <url de la carga> <réplicas esperadas>
  local dep="$1" url="$2" want="$3" pod secs
  pod="$(k get pods -l app="$dep" --field-selector=status.phase=Running -o jsonpath='{.items[0].metadata.name}')"
  say "4. Eliminar un pod de $dep ($pod) con carga sobre $url"
  start_load "load-$dep" "$url" "$DURATION"
  sleep 10
  echo "$(date -u +%H:%M:%S) kubectl delete pod $pod"
  k delete pod "$pod" --wait=false
  secs="$(wait_ready "$dep" "$want")"
  echo "Tiempo hasta recuperar $want réplica(s) lista(s): ${secs}s"
  finish_load "load-$dep" "$OUT_DIR/carga_${dep}_${RUN_ID}.log" "$DURATION"
  k get pods -l app="$dep" -o wide
  check "$dep recuperó sus $want réplicas" test "$secs" != TIMEOUT
}

kill_test agr-gateway-or  "http://agr-gateway-or:8080/elections" 2
kill_test agr-election-lo "http://agr-gateway-or:8080/elections" 2
kill_test agr-web-fr      "http://agr-web-fr:3000/api/health"    2

# ---------------------------------------------------------------------------------------------
say "5a. Cold Spare / una réplica: agr-results-lo (se reemplaza; mientras tanto no hay resultados)"
kill_test agr-results-lo "http://agr-gateway-or:8080/results/1" 1

say "5b. Cold Spare: agr-audit-lo (un solo escritor; Kubernetes crea el pod de reemplazo)"
KEY="$(k get secret agora-credentials -o jsonpath='{.data.ADMIN_API_KEY}' | base64 -d)"
verify_chain() {
  k run verify-audit --rm -i --restart=Never --quiet --labels=agora-prueba=carga --image="$CURL_IMAGE" --command -- \
    sh -c "sleep $NETPOL_WAIT; curl -s --max-time 10 -H 'X-API-Key: $KEY' http://agr-gateway-or:8080/admin/audit/verify"
}
echo "Cadena antes:"; verify_chain; echo
pod="$(k get pods -l app=agr-audit-lo -o jsonpath='{.items[0].metadata.name}')"
echo "$(date -u +%H:%M:%S) kubectl delete pod $pod"
k delete pod "$pod" --wait=false
secs="$(wait_ready agr-audit-lo 1)"
echo "Tiempo hasta recuperar agr-audit-lo: ${secs}s"
check "agr-audit-lo recuperado" test "$secs" != TIMEOUT
echo "Réplicas de agr-audit-lo tras la recuperación (debe ser 1):"
k get pods -l app=agr-audit-lo --no-headers | wc -l
echo "Cadena después:"; verify_chain; echo

# ---------------------------------------------------------------------------------------------
say "Resumen"
if [ "$FAIL" -eq 0 ]; then echo "Todas las comprobaciones pasaron."; else echo "$FAIL comprobación(es) fallaron."; fi
exit "$FAIL"
