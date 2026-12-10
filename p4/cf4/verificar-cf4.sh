#!/usr/bin/env bash
# p4/cf4/verificar-cf4.sh · CF4 · Circuit Breaker + Retry en agr-gateway-or.
#
# Congela agr-election-lo con "docker compose pause". El servicio sigue aceptando la
# conexión pero no contesta, que es el peor caso para quien lo llama. Luego mide, entrando
# por el proxy como un usuario, cuánto tarda GET /api/elections en cada fase del circuito:
#   1. Normal                  200 en milisegundos.
#   2. Servicio congelado      502 tras el tiempo máximo (5 s) mientras el circuito sigue
#                              cerrado; con 5 fallos seguidos el circuito se abre.
#   3. Circuito abierto        503 inmediato con Retry-After, sin llamar al servicio.
#   4. Llamada de prueba       pasado el tiempo de espera (10 s) sale una sola llamada; como
#                              el servicio sigue congelado falla y el circuito se vuelve a abrir.
#   5. Recuperación            con el servicio de vuelta, la llamada de prueba sale bien y el
#                              circuito se cierra.
# Al final muestra el estado de los circuitos y las transiciones del log del gateway.
#
# Uso (Git Bash, desde la raíz del repo, con AGORA levantado y una sola réplica del gateway):
#   bash p4/cf4/verificar-cf4.sh | tee p4/cf4/evidencia_cf4.txt
set -uo pipefail
# Sin MSYS_NO_PATHCONV: en Git Bash, curl (programa de Windows) necesita que la ruta
# del archivo temporal (/tmp/...) se traduzca a una ruta de Windows.

URL="${BASE_URL:-https://localhost/api}/elections"
RESET_S=$(( ${CB_RESET_TIMEOUT_MS:-10000} / 1000 + 1 ))
trap 'docker compose unpause agr-election-lo >/dev/null 2>&1' EXIT
fails=0

get() {  # get <n.º> <descripción> <código esperado> <"rapido"|"lento"|"-">
  local code secs retry ms speed mark="OK"
  # Sin archivos temporales: el curl de Git Bash en Windows no puede escribir en /tmp.
  # La última línea trae el código, el tiempo y la cabecera Retry-After.
  read -r code secs retry < <(curl -ksS -w '\n%{http_code} %{time_total} %header{retry-after}\n' "$URL" | tail -n 1 | tr -d '\r')
  ms=$(awk -v s="${secs:-0}" 'BEGIN { printf "%d", s * 1000 }')
  speed="-"; [[ "$4" != "-" ]] && { (( ms < 1000 )) && speed="rapido" || speed="lento"; }
  [[ "$code" == "$3" && "$speed" == "$4" ]] || { mark="FALLA"; fails=$((fails + 1)); }
  printf "%-3s %-46s %s  %6d ms  Retry-After: %-3s %s\n" "$1" "$2" "$code" "$ms" "${retry:--}" "$mark"
}

circuits() {  # estado de los circuitos, leído dentro del gateway (el proxy no expone /admin)
  docker compose exec -T agr-gateway-or node -e '
    fetch("http://localhost:8080/admin/circuits", { headers: { "X-API-Key": process.env.ADMIN_API_KEY } })
      .then((r) => r.json())
      .then(({ circuits }) => {
        console.log("    servicio          estado     fallos  reabre en  aperturas  rechazadas");
        for (const c of circuits)
          console.log("    " + c.service.padEnd(18) + c.state.padEnd(11) + String(c.consecutive_failures).padEnd(8) +
            (c.retry_after_s === null ? "-" : c.retry_after_s + " s").padEnd(11) +
            String(c.opened_total).padEnd(11) + c.rejected_total);
      });'
}

START=$(date -u +%Y-%m-%dT%H:%M:%SZ)
echo "AGORA · Prototipo 4 · CF4 · Circuit Breaker + Retry (agr-gateway-or)"
echo "Fecha: $(date '+%Y-%m-%d %H:%M:%S %z') · Entrada: GET $URL"
echo "=============================================================================="
echo
echo "1. Sistema normal"
get 1 "agr-election-lo responde" 200 rapido
circuits
echo
echo "2. agr-election-lo congelado (docker compose pause): el circuito sigue cerrado"
docker compose pause agr-election-lo >/dev/null
for i in 2 3 4 5 6; do
  get "$i" "Petición $((i - 1)) de 5: espera el tiempo máximo" 502 lento
done
echo
echo "3. Circuito abierto: el gateway responde sin llamar al servicio"
for i in 7 8 9; do
  get "$i" "Petición con el circuito abierto" 503 rapido
done
circuits
echo
echo "4. Pasan ${RESET_S} s: sale una llamada de prueba y el servicio sigue congelado"
sleep "$RESET_S"
get 10 "Llamada de prueba (semiabierto), falla" 502 lento
get 11 "El circuito vuelve a abrirse" 503 rapido
echo
echo "5. agr-election-lo vuelve (docker compose unpause)"
docker compose unpause agr-election-lo >/dev/null
echo "    Esperando ${RESET_S} s a que el circuito permita la llamada de prueba..."
sleep "$RESET_S"
get 12 "Llamada de prueba (semiabierto), sale bien" 200 rapido
get 13 "Circuito cerrado, sistema normal" 200 rapido
circuits
echo
echo "6. Transiciones registradas por el gateway"
docker compose logs --no-log-prefix --since "$START" agr-gateway-or 2>/dev/null |
  grep '"circuit"' | sed 's/^/    /'
echo
echo "=============================================================================="
if (( fails == 0 )); then echo "Resultado: 13/13 comprobaciones OK"; else echo "Resultado: $fails comprobaciones con FALLA"; fi
