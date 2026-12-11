#!/usr/bin/env bash
# p4/rd1/reparto-por-replica.sh · RD1 Load Balancer (Cristian)
#
# Cuenta cuántas peticiones atendió cada réplica de agr-gateway-or según el log de agr-proxy-rp: la columna up= de
# nginx.conf dice qué réplica respondió (IP:puerto del pod). Traduce cada IP al pod y a su nodo, y muestra el reparto
# total, el de cada réplica del proxy (cada una balancea por su lado), los errores 5xx, el tiempo medio de respuesta
# de cada réplica (columna urt=) y la hora de su primera petición en la ventana.
#
# Uso, desde la raíz del repo:
#   Después de una corrida de k6 (pruebas de Maicol), con una ventana que la cubra:
#     SINCE=15m bash p4/rd1/reparto-por-replica.sh | tee p4/rd1/E-RD1_reparto.txt
#   Con una carga propia (GET /api/elections en paralelo desde este equipo):
#     CARGA=3000 bash p4/rd1/reparto-por-replica.sh
#   Réplica nueva (medida d de RD1): con carga corriendo,
#     kubectl -n agora scale deployment/agr-gateway-or --replicas=3
#   y al minuto SINCE=5m bash p4/rd1/reparto-por-replica.sh: se compara "lista desde" con "primera petición".
#
# Variables: NS (agora), SINCE (10m), CARGA, CONCURRENCIA (20), NODE_IP (entrada para CARGA),
#            MIN y MAX (rango aceptado por réplica, en %; por defecto el reparto ideal ± 10 puntos).
set -uo pipefail
export MSYS_NO_PATHCONV=1

NS="${NS:-agora}"
SINCE="${SINCE:-10m}"
CONC="${CONCURRENCIA:-20}"
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
k() { kubectl -n "$NS" "$@"; }

logargs=(--since="$SINCE")
if [[ -n "${CARGA:-}" ]]; then
  if [[ -z "${NODE_IP:-}" ]]; then
    NODE_IP=$(k get svc agr-proxy-rp -o jsonpath='{.status.loadBalancer.ingress[0].ip}' 2>/dev/null)
    [[ -n "$NODE_IP" ]] || NODE_IP=$(kubectl get nodes -o jsonpath='{.items[0].status.addresses[?(@.type=="InternalIP")].address}')
  fi
  inicio=$(date -u -d '5 seconds ago' +%Y-%m-%dT%H:%M:%SZ 2>/dev/null || date -u +%Y-%m-%dT%H:%M:%SZ)
  echo "Carga: $CARGA peticiones GET /api/elections, $CONC en paralelo, entrando por $NODE_IP"
  seq "$CARGA" | xargs -P "$CONC" -I{} curl -sk -o /dev/null -w '%{http_code}\n' --max-time 15 \
    --resolve "localhost:443:$NODE_IP" https://localhost/api/elections > "$tmp/codigos"
  echo "Códigos recibidos por el cliente:"; sort "$tmp/codigos" | uniq -c | sed 's/^/   /'
  sleep 2
  logargs=(--since-time="$inicio")
fi

# IP de pod -> nombre, nodo y hora en que quedó lista (las réplicas borradas en la ventana ya no aparecen)
k get pods -l app=agr-gateway-or -o jsonpath='{range .items[*]}{.status.podIP}{" "}{.metadata.name}{" "}{.spec.nodeName}{" "}{.status.conditions[?(@.type=="Ready")].lastTransitionTime}{"\n"}{end}' > "$tmp/pods"
k logs -l app=agr-proxy-rp --prefix --tail=-1 --max-log-requests=10 "${logargs[@]}" > "$tmp/log" 2>/dev/null

listas=$(k get deployment agr-gateway-or -o jsonpath='{.status.readyReplicas}' 2>/dev/null)
alg=$(k exec deploy/agr-proxy-rp -- sh -c "sed -n '/upstream agr_gateway/,/}/p' /etc/nginx/nginx.conf" 2>/dev/null |
        grep -oE 'least_conn|ip_hash|random|hash' | head -1)
destino=$(k exec deploy/agr-proxy-rp -- sh -c "sed -n '/upstream agr_gateway/,/}/p' /etc/nginx/nginx.conf" 2>/dev/null |
            awk '$1=="server"{print $2}')
echo
echo "AGORA · Prototipo 4 · RD1 · Reparto de peticiones entre las réplicas de agr-gateway-or"
echo "Fecha: $(date '+%Y-%m-%d %H:%M:%S %z') · Ventana del log: ${logargs[0]#--} · Réplicas listas del gateway: ${listas:-?}"
echo "Upstream agr_gateway: ${alg:-round robin} sobre ${destino:-?}"
echo

awk -v podsfile="$tmp/pods" -v min="${MIN:-}" -v max="${MAX:-}" '
BEGIN {
  while ((getline line < podsfile) > 0) {
    split(line, f, " "); name[f[1]] = f[2]; node[f[1]] = f[3]; ready[f[1]] = f[4]
  }
}
{
  i = index($0, " up="); if (i == 0) next
  up = substr($0, i + 4); n = split(up, a, ", "); last = a[n]   # con reintento: la última réplica es la que respondió
  if (last !~ /:8080$/) next                                     # solo el upstream del gateway
  ip = last; sub(/:8080$/, "", ip)
  proxy = "-"
  if (substr($0, 1, 5) == "[pod/") { s = substr($0, 6); proxy = substr(s, 1, index(s, "/") - 1) }
  st = ""; if (match($0, /" [0-9][0-9][0-9] /)) st = substr($0, RSTART + 2, 3)
  urt = 0; j = index($0, " urt=")
  if (j > 0) { r = substr($0, j + 5); r = substr(r, 1, index(r, " up=") - 1); m = split(r, b, ", "); urt = b[m] + 0 }
  t = ""; if (match($0, /\[[0-9][0-9]\/[A-Za-z]+\/[0-9]+:[0-9:]+ [-+][0-9]+\]/)) t = substr($0, RSTART + 1, RLENGTH - 2)
  total++; cnt[ip]++; sum[ip] += urt; pc[proxy SUBSEP ip]++; proxies[proxy] = 1
  if (st ~ /^5/) { err5++; e5[ip]++ }
  if (!(ip in first)) first[ip] = t
}
END {
  if (total == 0) { print "No hay peticiones al gateway en la ventana (¿SINCE muy corto o el log no tiene up=?)."; exit 2 }
  nrep = 0; for (ip in cnt) nrep++
  ideal = 100 / nrep
  if (min == "") min = ideal - 10; if (max == "") max = ideal + 10
  printf "Peticiones al gateway: %d · errores 5xx: %d (%.2f %%) · réplicas que recibieron tráfico: %d · ideal: %.1f %%\n\n", \
         total, err5, 100 * err5 / total, nrep, ideal
  printf "%-34s %-14s %-15s %10s %8s %10s %6s  %-26s %s\n", "Réplica (pod)", "Nodo", "IP", "Peticiones", "%", "urt medio", "5xx", "Primera petición", "Lista desde"
  ok = 1
  for (ip in cnt) {
    p = 100 * cnt[ip] / total; if (p < min || p > max) ok = 0
    pod = (ip in name) ? name[ip] : "(pod ya no existe)"
    printf "%-34s %-14s %-15s %10d %7.1f%% %8.1f ms %6d  %-26s %s\n", pod, (ip in node) ? node[ip] : "-", ip, cnt[ip], p, \
           1000 * sum[ip] / cnt[ip], e5[ip] + 0, first[ip], (ip in ready) ? ready[ip] : "-"
  }
  print ""
  print "Reparto dentro de cada réplica del proxy (cada una balancea con su propia cuenta de conexiones):"
  for (px in proxies) {
    line = "  " px ":"; tp = 0
    for (ip in cnt) tp += pc[px SUBSEP ip]
    for (ip in cnt) if (pc[px SUBSEP ip] > 0) line = line sprintf("  %s %d (%.1f %%)", (ip in name) ? name[ip] : ip, pc[px SUBSEP ip], 100 * pc[px SUBSEP ip] / tp)
    print line
  }
  print ""
  printf "Rango aceptado por réplica: %.1f %% – %.1f %%  ->  %s\n", min, max, (ok ? "CUMPLE" : "NO CUMPLE")
  exit (ok ? 0 : 1)
}' "$tmp/log"
