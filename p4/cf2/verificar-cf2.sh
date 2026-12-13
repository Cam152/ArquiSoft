#!/usr/bin/env bash
# CF2 · Service Discovery: verificación en el clúster k3s (namespace agora).
#
# Qué hace:
#   1. Lista los Services, sus selectores, puertos y endpoints, y comprueba que cada uno tenga al menos un endpoint listo.
#   2. Comprueba CoreDNS y la resolución de cada nombre de Service (corto y completo) desde un pod del clúster.
#   3. Comprueba el sistema de punta a punta por nombres DNS: inicio de sesión (gateway -> auth), elecciones
#      (gateway -> election) y resultados (gateway -> results).
#   4. Reemplaza TODOS los pods de los componentes (rollout restart): cambian las IP de los pods y de los
#      endpoints, los nombres no, y el sistema responde igual.
#   5. Escala el gateway a 3 réplicas y vuelve a 2: el Service incorpora y retira endpoints sin cambiar de nombre.
#
# Requisitos: kubectl apuntando al clúster, AGORA desplegado en el namespace agora y salida a internet de los
# nodos para bajar busybox:1.28 y curlimages/curl. Desde la raíz del repositorio:
#   bash p4/cf2/verificar-cf2.sh
# Variables opcionales: NS (agora), CURL_IMAGE, DNS_IMAGE.
#
# El resultado completo queda en p4/cf2/evidencia_cf2.txt.
set -uo pipefail

NS="${NS:-agora}"
CURL_IMAGE="${CURL_IMAGE:-curlimages/curl:8.10.1}"
DNS_IMAGE="${DNS_IMAGE:-busybox:1.28}"
OUT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RUN_STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
RUN_ID="$RUN_STAMP"
suffix=1
while [[ -e "$OUT_DIR/evidencia_cf2_${RUN_ID}.txt" ]]; do
  RUN_ID="${RUN_STAMP}_${suffix}"
  suffix=$((suffix + 1))
done
exec > >(tee "$OUT_DIR/evidencia_cf2_${RUN_ID}.txt") 2>&1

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

# Servicio:puerto de los componentes de AGORA (los de bases y broker son de Esteban y también se resuelven).
APPS=(agr-web-fr:3000 agr-gateway-or:8080 agr-auth-lo:8081 agr-voter-lo:8001 agr-election-lo:8000 agr-vote-lo:8002 agr-results-lo:8004 agr-audit-lo:8005)
DATA=(agr-auth-db:5432 agr-elections-db:5432 agr-voters-db:5432 agr-votes-db:27017 agr-audit-db:27017 agr-results-db:6379 agr-broker-as:5672)
DEPLOYS=(agr-web-fr agr-gateway-or agr-auth-lo agr-voter-lo agr-election-lo agr-vote-lo agr-results-lo agr-audit-lo)

# Comandos de un solo uso dentro del clúster.
incluster() { # <nombre> <imagen> <comando...>
  local name="$1" image="$2" status

  shift 2

  # Elimina cualquier pod anterior con el mismo nombre.
  k delete pod "$name" --ignore-not-found --wait=true >/dev/null 2>&1

  # Crea un pod temporal que permanece activo.
  k run "$name" \
    --restart=Never \
    --labels=agora-prueba=carga \
    --image="$image" \
    --command -- sleep 3600 >/dev/null || return 1

  # Espera a que el pod esté listo.
  if ! k wait --for=condition=Ready "pod/$name" --timeout=120s >/dev/null; then
    echo "ERROR: el pod temporal $name no llegó a estar listo."
    k describe pod "$name"
    k delete pod "$name" --ignore-not-found --wait=false >/dev/null 2>&1
    return 1
  fi
  sleep "$NETPOL_WAIT"   # que kube-router incluya el pod nuevo en las NetworkPolicies

  # Ejecuta el comando y conserva su código de salida.
  k exec "$name" -- "$@"
  status=$?

  # Limpia el pod temporal.
  k delete pod "$name" --ignore-not-found --wait=false >/dev/null 2>&1

  return "$status"
}
http() { incluster "curl-$RANDOM" "$CURL_IMAGE" curl -s --max-time 10 "$@"; }
http_code() { # <url> -> código HTTP; salida y error diferenciados cuando no hay código
  local url="$1" output status
  output="$(http -o /dev/null -w '%{http_code}' "$url" 2>&1)"
  status=$?
  if [ "$status" -ne 0 ]; then
    printf 'SIN_RESPUESTA_HTTP (kubectl exec/curl exit=%s): %s' "$status" "$output"
    return "$status"
  fi
  printf '%s' "$output"
}

endpoint_ips() { # <service> -> IP de los pods detrás del Service, ordenadas
  k get endpoints "$1" -o jsonpath='{range .subsets[*].addresses[*]}{.ip}{"\n"}{end}' | sort | paste -sd, -
}

echo "CF2 · Service Discovery · $(date -u +%Y-%m-%dT%H:%M:%SZ) · namespace=$NS"

# ---------------------------------------------------------------------------------------------
say "1. Services, selectores, puertos y endpoints"
k get svc -o custom-columns=NOMBRE:.metadata.name,TIPO:.spec.type,CLUSTER-IP:.spec.clusterIP,PUERTOS:.spec.ports[*].port,SELECTOR:.spec.selector
k get endpoints
for item in "${APPS[@]}" "${DATA[@]}"; do
  svc="${item%%:*}"
  ips="$(endpoint_ips "$svc")"
  check "Service $svc con endpoints listos ($ips)" test -n "$ips"
done
for item in "${APPS[@]}"; do
  svc="${item%%:*}"; port="${item##*:}"
  have="$(k get svc "$svc" -o jsonpath='{.spec.ports[0].port}')"
  check "Service $svc expone el puerto $port" test "$have" = "$port"
done

# ---------------------------------------------------------------------------------------------
say "2. CoreDNS y resolución de nombres"
kubectl -n kube-system get pods -l k8s-app=kube-dns -o wide
check "CoreDNS con pods en ejecución" test "$(kubectl -n kube-system get pods -l k8s-app=kube-dns --field-selector=status.phase=Running --no-headers | wc -l)" -ge 1
for item in "${APPS[@]}" "${DATA[@]}"; do
  svc="${item%%:*}"
  out="$(incluster "dns-test" "$DNS_IMAGE" nslookup "$svc.$NS.svc.cluster.local" 2>&1)"
  echo "--- nslookup $svc.$NS.svc.cluster.local"; echo "$out"
  check "$svc resuelve por su nombre completo" bash -c 'echo "$1" | grep -q "^Address 1: [0-9]"' _ "$out"
done
echo "--- nombre corto (desde un pod del mismo namespace, como lo usa el gateway)"
out="$(incluster "dns-test" "$DNS_IMAGE" nslookup agr-auth-lo 2>&1)"; echo "$out"
check "agr-auth-lo resuelve por su nombre corto" bash -c 'echo "$1" | grep -q "^Address 1: [0-9]"' _ "$out"

# ---------------------------------------------------------------------------------------------
functional_checks() { # imprime una línea OK/FALLA por cada cadena de llamadas
  local label="$1" body code attempt login_ok=0 request_status

  # gateway -> agr-auth-lo
  # Reintenta porque Auth puede tardar en estar disponible después del rollout.
  for attempt in $(seq 1 12); do
    body="$(http -X POST -H 'Content-Type: application/json' -d '{"document":"1001","password":"123456"}' http://agr-gateway-or:8080/auth/login 2>/dev/null || true)"

    if echo "$body" | grep -qi 'access_token'; then
      login_ok=1
      break
    fi

    echo "Intento $attempt/12 de login sin token; esperando 5 segundos..."
    sleep 5
  done

  check "$label: login 1001 (gateway -> agr-auth-lo) devuelve token" test "$login_ok" = 1

  # gateway -> agr-election-lo
  code="$(http_code http://agr-gateway-or:8080/elections)"
  request_status=$?
  if [ "$request_status" -eq 0 ]; then
    check "$label: GET /elections (gateway -> agr-election-lo) = 200 ($code)" test "$code" = 200
  else
    echo "$label: GET /elections sin código HTTP; $code"
    check "$label: GET /elections no obtuvo respuesta HTTP" false
  fi

  # gateway -> agr-results-lo
  code="$(http_code http://agr-gateway-or:8080/results/1)"
  request_status=$?
  if [ "$request_status" -eq 0 ]; then
    check "$label: GET /results/1 (gateway -> agr-results-lo) = 200 ($code)" test "$code" = 200
  else
    echo "$label: GET /results/1 sin código HTTP; $code"
    check "$label: GET /results/1 no obtuvo respuesta HTTP" false
  fi

  # web -> gateway (SSR)
  code="$(http_code http://agr-web-fr:3000/api/health)"
  request_status=$?
  if [ "$request_status" -eq 0 ]; then
    check "$label: GET agr-web-fr /api/health = 200 ($code)" test "$code" = 200
  else
    echo "$label: GET agr-web-fr /api/health sin código HTTP; $code"
    check "$label: GET agr-web-fr /api/health no obtuvo respuesta HTTP" false
  fi
}

say "3. Sistema de punta a punta por nombres DNS (antes del reemplazo)"
functional_checks "antes"

# ---------------------------------------------------------------------------------------------
say "4. Reemplazo de todos los pods: cambian las IP, no los nombres"
declare -A PODS_BEFORE IPS_BEFORE
for d in "${DEPLOYS[@]}"; do
  PODS_BEFORE[$d]="$(k get pods -l app="$d" -o jsonpath='{range .items[*]}{.metadata.name}{"\n"}{end}' | sort | paste -sd, -)"
  IPS_BEFORE[$d]="$(endpoint_ips "$d")"
  echo "ANTES  $d  pods=${PODS_BEFORE[$d]}  endpoints=${IPS_BEFORE[$d]}  clusterIP=$(k get svc "$d" -o jsonpath='{.spec.clusterIP}')"
done
CLUSTER_IP_GW_BEFORE="$(k get svc agr-gateway-or -o jsonpath='{.spec.clusterIP}')"
for d in "${DEPLOYS[@]}"; do k rollout restart deploy/"$d" >/dev/null; done
for d in "${DEPLOYS[@]}"; do k rollout status deploy/"$d" --timeout=300s; done
for d in "${DEPLOYS[@]}"; do
  ips_after="$(endpoint_ips "$d")"
  echo "DESPUÉS $d  pods=$(k get pods -l app="$d" -o jsonpath='{range .items[*]}{.metadata.name}{"\n"}{end}' | sort | paste -sd, -)  endpoints=$ips_after"
  check "$d: las IP de sus endpoints cambiaron tras reemplazar los pods" test "$ips_after" != "${IPS_BEFORE[$d]}"
done
check "El Service agr-gateway-or conserva su nombre y su ClusterIP" test "$(k get svc agr-gateway-or -o jsonpath='{.spec.clusterIP}')" = "$CLUSTER_IP_GW_BEFORE"
say "   Sistema de punta a punta tras el reemplazo (mismos nombres, otras IP)"
functional_checks "después"

# ---------------------------------------------------------------------------------------------
say "5. Escalar el gateway: el Service sigue siendo el mismo, los endpoints cambian"
echo "Réplicas actuales: $(k get deploy agr-gateway-or -o jsonpath='{.spec.replicas}')  endpoints: $(endpoint_ips agr-gateway-or)"
ORIGINAL="$(k get deploy agr-gateway-or -o jsonpath='{.spec.replicas}')"
k scale deploy/agr-gateway-or --replicas=3 >/dev/null
k rollout status deploy/agr-gateway-or --timeout=180s
n="$(endpoint_ips agr-gateway-or | tr ',' '\n' | grep -c .)"
echo "Con 3 réplicas, endpoints: $(endpoint_ips agr-gateway-or)"
check "agr-gateway-or tiene 3 endpoints con 3 réplicas ($n)" test "$n" = 3
functional_checks "3 réplicas"
k scale deploy/agr-gateway-or --replicas="$ORIGINAL" >/dev/null
k rollout status deploy/agr-gateway-or --timeout=180s
echo "Restaurado a $ORIGINAL réplicas, endpoints: $(endpoint_ips agr-gateway-or)"

# ---------------------------------------------------------------------------------------------
say "Resumen"
if [ "$FAIL" -eq 0 ]; then echo "Todas las comprobaciones pasaron."; else echo "$FAIL comprobación(es) fallaron."; fi
exit "$FAIL"
