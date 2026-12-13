#!/usr/bin/env bash
# probar-flujo-k8s.sh — Con las NetworkPolicies aplicadas, AGORA sigue funcionando de punta a punta (S3, P4).
# Responsable: Camilo. Entra por el proxy, como un cliente externo, y recorre los flujos permitidos:
#   página (F21) · elecciones (F22 -> F7 -> F12) · login (F5 -> F11) · voto (F6/F13, F8/F14, F17)
#   · resultados (F9/F15, F18) · resultados en vivo SSE · auditoría (F19/F16, F4 -> F10) · IO1 (F23 -> F24)
#
# Uso (Git Bash o Linux, desde la raíz del repo):
#   NODE_IP=<IP de un nodo> bash p4/seguridad/s3/probar-flujo-k8s.sh
#   k3d en el mismo equipo:  PORT=9443 bash p4/seguridad/s3/probar-flujo-k8s.sh
# Variables: NODE_IP (127.0.0.1), PORT (443), DOC (documento que vota: 1003), CLAVE (123456), ELECCION (1),
#            CERT (p3/s1/certs/localhost.crt). El certificado se valida (sin -k) con --resolve localhost.
# Cada votante vota una vez: si DOC ya votó, el voto responde 409 y la prueba lo cuenta como correcto.
set -uo pipefail
NS="${NS:-agora}"
NODE_IP="${NODE_IP:-127.0.0.1}"
PORT="${PORT:-443}"
DOC="${DOC:-1003}"
CLAVE="${CLAVE:-123456}"
ELECCION="${ELECCION:-1}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
CERT="${CERT:-$ROOT/p3/s1/certs/localhost.crt}"
BASE="https://localhost:$PORT"
C=(curl -sS --max-time 10 --cacert "$CERT" --resolve "localhost:$PORT:$NODE_IP")
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
fails=0
check() { # $1 id  $2 descripción  $3 ok(0/1)  $4 detalle
  if [[ "$3" == 0 ]]; then printf '  OK     %-6s %-52s %s\n' "$1" "$2" "$4"
  else printf '  FALLA  %-6s %-52s %s\n' "$1" "$2" "$4"; fails=$((fails + 1)); fi
}
code() { "${C[@]}" -o "$TMP/body" -w '%{http_code}' "$@" 2>/dev/null; }

echo "AGORA en k3s con NetworkPolicies · flujo completo por $BASE (nodo $NODE_IP)"
echo "$(date '+%Y-%m-%d %H:%M:%S %z') · NetworkPolicies en $NS: $(kubectl -n "$NS" get networkpolicy --no-headers 2>/dev/null | wc -l | tr -d ' ')"
echo

c=$(code "$BASE/"); check E1 "Página de inicio (proxy -> web)" "$([[ $c == 200 ]]; echo $?)" "HTTP $c"
c=$(code "$BASE/api/elections"); n=$(grep -o '"id"' "$TMP/body" | wc -l | tr -d ' ')
check E2 "Elecciones (proxy -> gateway -> election -> base)" "$([[ $c == 200 && $n -gt 0 ]]; echo $?)" "HTTP $c, $n elecciones"

c=$(code -H 'Content-Type: application/json' -d "{\"document\":\"$DOC\",\"password\":\"$CLAVE\"}" "$BASE/api/auth/login")
token=$(sed -n 's/.*"access_token":"\([^"]*\)".*/\1/p' "$TMP/body")
check E3 "Inicio de sesión (gateway -> auth -> base)" "$([[ $c == 200 && -n $token ]]; echo $?)" "HTTP $c, documento $DOC"

cand=$("${C[@]}" "$BASE/api/elections/$ELECCION" 2>/dev/null | sed -n 's/.*"candidates":\[{"id":\([0-9]*\).*/\1/p')
before=$("${C[@]}" "$BASE/api/results/$ELECCION" 2>/dev/null | sed -n 's/.*"total_votes":\([0-9]*\).*/\1/p')
c=$(code -H "Authorization: Bearer $token" -H 'Content-Type: application/json' \
  -d "{\"election_id\":$ELECCION,\"candidate_id\":${cand:-1}}" "$BASE/api/votes")
check E4 "Voto: saga voter + vote, evento al broker" "$([[ $c == 201 || $c == 409 ]]; echo $?)" "HTTP $c$([[ $c == 409 ]] && echo ' (ya había votado)')"

after="$before"
for _ in $(seq 1 20); do
  after=$("${C[@]}" "$BASE/api/results/$ELECCION" 2>/dev/null | sed -n 's/.*"total_votes":\([0-9]*\).*/\1/p')
  [[ $c != 201 || "${after:-0}" -gt "${before:-0}" ]] && break
  sleep 0.5
done
ok=1; [[ -n "$after" ]] && { [[ $c == 409 ]] || [[ "$after" -gt "${before:-0}" ]]; } && ok=0
check E5 "Resultados (results consume del broker, Redis)" "$ok" "total_votes $before -> $after"

ct=$("${C[@]}" --max-time 3 -o /dev/null -w '%{content_type}' "$BASE/api/results/$ELECCION/stream" 2>/dev/null)
check E6 "Resultados en vivo (SSE)" "$([[ $ct == text/event-stream* ]]; echo $?)" "$ct"

KEY=$(kubectl -n "$NS" get secret agr-interop-keys -o jsonpath='{.data.INTEROP_API_KEYS}' 2>/dev/null | base64 -d | cut -d, -f1)
c=$(code -H "X-Interop-Key: $KEY" "$BASE/interop/v1/elections/$ELECCION/results")
tv=$(sed -n 's/.*"total_votes":\([0-9]*\).*/\1/p' "$TMP/body")
check E7 "IO1: resultados para un sistema externo" "$([[ $c == 200 && "$tv" == "$after" ]]; echo $?)" "HTTP $c, total_votes $tv"

# CLI de administración: pod bajo demanda con la etiqueta app=agr-admin-fr (F4), igual que en la operación normal.
ADMIN=$(kubectl -n "$NS" get secret agora-credentials -o jsonpath='{.data.ADMIN_API_KEY}' | base64 -d)
out=$(kubectl -n "$NS" run "flujo-cli-$RANDOM" --rm -i --restart=Never --quiet --labels=app=agr-admin-fr \
  --image="${CLI_IMAGE:-busybox:1.36}" --command -- sh -c "sleep 10; wget -qO- --header 'X-API-Key: $ADMIN' http://agr-gateway-or:8080/admin/audit/verify" 2>&1)
check E8 "Auditoría: CLI -> gateway -> audit (cadena válida)" "$([[ $out == *'"valid":true'* ]]; echo $?)" "$(echo "$out" | grep -o '"valid":[a-z]*,"total_events":[0-9]*' | head -1)"

echo
echo "Fallas: $fails"
exit $(( fails > 0 ))
