#!/usr/bin/env bash
# verificar-io1.sh — IO1 · Interoperabilidad: API de resultados para sistemas externos (Prototipo 4). Camilo.
#
# Desde fuera del clúster, como lo haría el sistema externo:
#   1. sistema_externo.py   descarga el contrato del servidor y valida contra él cada respuesta real (JSON, CSV y
#                           errores RFC 9457), con el certificado de S1 validado.
#   2. Schemathesis         genera cientos de peticiones a partir del contrato (valores límite, tipos inválidos,
#                           métodos no declarados) y comprueba que cada respuesta cumpla el contrato y RFC 9110.
#   3. Falla de AGORA       se apaga agr-results-lo: el sistema externo recibe 503 RFC 9457 con Retry-After, rápido
#                           (CF4 en el gateway), y al volver el servicio todo se recupera solo.
#
# Uso (Git Bash o Linux, desde la raíz del repo, con kubectl apuntando al clúster):
#   bash p4/io1/verificar-io1.sh 2>&1 | tee p4/io1/evidencia_io1.txt
# Variables: BASE_URL (https://localhost/interop/v1; k3d local: https://localhost:9443/interop/v1),
#   CA (p3/s1/certs/localhost.crt), PY (python con PyYAML y jsonschema), ST (schemathesis: st), NS (agora),
#   FALLA=0 para no apagar agr-results-lo.
# Dependencias del equipo que prueba:  pip install pyyaml jsonschema schemathesis
set -uo pipefail
NS="${NS:-agora}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
BASE_URL="${BASE_URL:-https://localhost/interop/v1}"
CA="${CA:-$ROOT/p3/s1/certs/localhost.crt}"
PY="${PY:-python}"
ST="${ST:-st}"
export PYTHONIOENCODING=utf-8
KEY=$(kubectl -n "$NS" get secret agr-interop-keys -o jsonpath='{.data.INTEROP_API_KEYS}' | base64 -d | cut -d, -f1)
[[ -z "$KEY" ]] && { echo "Falta el Secret agr-interop-keys (bash p4/io1/crear-secret-interop.sh)." >&2; exit 1; }
fails=0
BODY=$(mktemp); trap 'rm -f "$BODY"' EXIT

echo "IO1 · API de resultados para sistemas externos · $(date '+%Y-%m-%d %H:%M:%S %z')"
echo "Rama $(git rev-parse --abbrev-ref HEAD 2>/dev/null) ($(git rev-parse --short HEAD 2>/dev/null)) · clúster $(kubectl config current-context) · $BASE_URL"
kubectl -n "$NS" get deploy agr-interop-io -o wide --no-headers | awk '{print "agr-interop-io: " $2 " réplicas listas, imagen " $7}'
echo

echo "== 1. Un sistema externo consume la API usando solo el contrato =="
BASE_URL="$BASE_URL" INTEROP_KEY="$KEY" CA="$CA" "$PY" "$ROOT/p4/io1/sistema_externo.py" || fails=$((fails + 1))
echo

echo "== 2. Schemathesis: pruebas generadas a partir del contrato =="
if command -v "$ST" >/dev/null 2>&1; then
  out=$("$ST" run "$BASE_URL/openapi.yaml" --url "$BASE_URL" --tls-verify "$CA" -H "X-Interop-Key: $KEY" \
    --checks all --max-examples "${EJEMPLOS:-30}" --rate-limit 8/s --no-color 2>&1); rc=$?
  # Con fallas se muestra el detalle completo; si no, solo el resumen.
  if [[ $rc != 0 ]]; then echo "$out"; fails=$((fails + 1)); else echo "$out" | sed -n '/SUMMARY/,$p'; fi
else
  echo "  (sin schemathesis en el PATH: pip install schemathesis, o ST=<ruta de st>)"
fi
echo

if [[ "${FALLA:-1}" == 1 ]]; then
  echo "== 3. AGORA falla: el sistema externo recibe 503 RFC 9457 con Retry-After =="
  url="$BASE_URL/elections/1/results"
  req() { curl -sS --cacert "$CA" -H "X-Interop-Key: $KEY" -o $BODY -w '%{http_code} %{time_total}' "$url" 2>/dev/null; }
  base=$(req); echo "  Con todo arriba:            HTTP ${base%% *} en ${base##* } s"
  kubectl -n "$NS" scale deploy/agr-results-lo --replicas=0 >/dev/null
  kubectl -n "$NS" wait --for=delete pod -l app=agr-results-lo --timeout=90s >/dev/null 2>&1
  for i in $(seq 1 8); do
    r=$(req); ra=$(curl -sS --cacert "$CA" -H "X-Interop-Key: $KEY" -D - -o /dev/null "$url" 2>/dev/null | tr -d '\r' | sed -n 's/^[Rr]etry-[Aa]fter: //p')
    printf '  Sin agr-results-lo, #%d:    HTTP %s en %s s · Retry-After %s · %s\n' "$i" "${r%% *}" "${r##* }" "${ra:--}" "$(head -c 70 $BODY)"
    [[ "${r%% *}" == 503 && -n "$ra" ]] || fails=$((fails + 1))
  done
  t0=$(date +%s)
  kubectl -n "$NS" scale deploy/agr-results-lo --replicas=1 >/dev/null
  kubectl -n "$NS" rollout status deploy/agr-results-lo --timeout=180s >/dev/null
  code=""
  for _ in $(seq 1 60); do r=$(req); code="${r%% *}"; [[ "$code" == 200 ]] && break; sleep 1; done
  echo "  agr-results-lo de vuelta:   HTTP $code a los $(( $(date +%s) - t0 )) s de pedir la réplica (sin reiniciar nada más)"
  [[ "$code" == 200 ]] || fails=$((fails + 1))
fi

echo
echo "Fallas: $fails"
exit $(( fails > 0 ))
