#!/usr/bin/env bash
# p4/seguridad/verificar-borde-k8s.sh · S1, S2 y S4 en k3s (Cristian)
#
# Repite en el clúster las pruebas de seguridad del borde del P3 (p3/s1, p3/s2 y p3/s4). Entra por la IP de un nodo,
# como un cliente externo. Cada línea dice qué se esperaba, qué se obtuvo y si cumple.
#
# Uso, desde la raíz del repo, con AGORA desplegado (kubectl apply -k k8s/) y desde un equipo FUERA del clúster
# (si corre en un nodo, S4.2 verá la IP del propio nodo):
#   bash p4/seguridad/verificar-borde-k8s.sh 2>&1 | tee p4/seguridad/evidencia_borde_k8s.txt
#   SOLO=s4 NODE_IP2=<IP del otro nodo> bash p4/seguridad/verificar-borde-k8s.sh
#
# Variables:
#   NODE_IP   IP por la que entra el cliente. Por defecto, la EXTERNAL-IP del Service agr-proxy-rp o la InternalIP del
#             primer nodo. Con PUERTO=30443 se prueba el NodePort en lugar del LoadBalancer.
#   NODE_IP2  IP del otro nodo. Si se da, S1 prueba también esa réplica y S4 reparte el ataque entre las dos.
#   NS (agora) · SOLO (s1, s2 o s4) · DOC_OK y CLAVE_OK (1005 y 123456: votante sembrado para el login correcto).
#
# TLS se valida de verdad, sin -k: el certificado de desarrollo es para "localhost", así que curl conecta a la IP del
# nodo con --resolve localhost:<puerto>:<IP> y lo verifica con --cacert contra el certificado del Secret.
set -uo pipefail
export MSYS_NO_PATHCONV=1   # Git Bash en Windows: no convertir rutas

NS="${NS:-agora}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
HTTPS_PORT="${PUERTO:-443}"
HTTP_PORT=80; [[ "$HTTPS_PORT" == 30443 ]] && HTTP_PORT=30080
DOC_OK="${DOC_OK:-1005}"
CLAVE_OK="${CLAVE_OK:-123456}"
SOLO="${SOLO:-}"
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
k() { kubectl -n "$NS" "$@"; }

for cmd in kubectl curl openssl base64; do
  command -v "$cmd" >/dev/null 2>&1 || { echo "ERROR: falta $cmd en el PATH." >&2; exit 2; }
done

if [[ -z "${NODE_IP:-}" ]]; then
  NODE_IP=$(k get svc agr-proxy-rp -o jsonpath='{.status.loadBalancer.ingress[0].ip}' 2>/dev/null)
  [[ -n "$NODE_IP" ]] || NODE_IP=$(kubectl get nodes -o jsonpath='{.items[0].status.addresses[?(@.type=="InternalIP")].address}')
fi
NODE_IP2="${NODE_IP2:-}"

# Certificado con el que se valida TLS: el mismo del Secret.
CERT="$tmp/agr-proxy-tls.crt"
k get secret agr-proxy-tls -o jsonpath='{.data.tls\.crt}' 2>/dev/null | base64 -d > "$CERT" 2>/dev/null
[[ -s "$CERT" ]] || { echo "ERROR: no existe el Secret $NS/agr-proxy-tls (bash p4/seguridad/crear-secret-tls.sh)." >&2; exit 2; }

fails=0; total=0; avisos=0
check() {  # check <id> <descripción> <esperado> <obtenido>
  total=$((total + 1))
  local mark="OK"; [[ "$3" == "$4" ]] || { mark="FALLA"; fails=$((fails + 1)); }
  printf "%-6s %-60s esperado: %-16s obtenido: %-16s %s\n" "$1" "$2" "$3" "$4" "$mark"
}
aviso() { avisos=$((avisos + 1)); printf "%-6s AVISO: %s\n" "$1" "$2"; }
nota()  { printf "       %s\n" "$*"; }
seccion() { echo; echo "== $* =="; }
quiere() { [[ -z "$SOLO" || "$SOLO" == "$1" ]]; }

# curl contra una IP de nodo, validando el certificado para "localhost"
cip() { local ip="$1"; shift
  curl -sS --max-time 10 --cacert "$CERT" \
       --resolve "localhost:$HTTPS_PORT:$ip" --resolve "localhost:$HTTP_PORT:$ip" "$@"; }
c()    { cip "$NODE_IP" "$@"; }
url()  { echo "https://localhost:$HTTPS_PORT$1"; }
code() { c -o /dev/null -w '%{http_code}' "$@" 2>/dev/null || true; }

echo "AGORA · Prototipo 4 · Seguridad del borde en k3s (S1, S2 y S4)"
echo "Fecha: $(date '+%Y-%m-%d %H:%M:%S %z') · Entrada: $NODE_IP:$HTTPS_PORT${NODE_IP2:+ y $NODE_IP2:$HTTPS_PORT} · Namespace: $NS"
echo "Réplicas del proxy:"
k get pods -l app=agr-proxy-rp --no-headers \
  -o custom-columns=POD:.metadata.name,NODO:.spec.nodeName,IP:.status.podIP,LISTO:.status.containerStatuses[0].ready 2>/dev/null |
  awk '{printf "       %s  nodo %s  IP %s  lista %s\n", $1, $2, $3, $4}'
echo "=================================================================================================================="

# Respuestas que revisan S1 (HSTS) y S2 (encabezados): página, API, error 404 y error 413.
recoger_respuestas() {
  c -D "$tmp/h1" -o /dev/null "$(url /)" 2>/dev/null
  c -D "$tmp/h2" -o /dev/null "$(url /api/health)" 2>/dev/null
  c -D "$tmp/h3" -o /dev/null "$(url /api/elections)" 2>/dev/null
  c -D "$tmp/h4" -o /dev/null "$(url /api/admin/elections)" 2>/dev/null
  head -c 1100000 /dev/zero | tr '\0' 'a' |
    c -D "$tmp/h5" -o /dev/null -X POST -H 'Content-Type: application/json' --data-binary @- "$(url /api/votes)" 2>/dev/null
  for i in 1 2 3 4 5; do touch "$tmp/h$i"; done   # si una petición falló, su archivo queda vacío
}
status_de() { head -1 "$tmp/h$1" | awk '{print $2}'; }
recoger_respuestas

login_usado=0
# -------------------------------------------------------------------------------------------------------------------
if quiere s1; then
  seccion "S1 · Secure Channel"
  for ip in $NODE_IP $NODE_IP2; do
    r12=$(cip "$ip" -o /dev/null -w '%{http_code}' --tlsv1.2 --tls-max 1.2 "$(url /api/health)" 2>/dev/null || true)
    r13=$(cip "$ip" -o /dev/null -w '%{http_code}' --tlsv1.3 "$(url /api/health)" 2>/dev/null || true)
    check S1.1 "TLS 1.2 aceptado (réplica del nodo $ip)" 200 "$r12"
    check S1.2 "TLS 1.3 aceptado (réplica del nodo $ip)" 200 "$r13"
  done
  for v in tls1_2 tls1_3; do
    nota "$v: $(openssl s_client -connect "$NODE_IP:$HTTPS_PORT" -servername localhost -"$v" </dev/null 2>/dev/null |
                 grep -E '^ *(Protocol|Cipher) *:' | tr -s ' ' | paste -sd' ' -)"
  done

  tls11=$(openssl s_client -connect "$NODE_IP:$HTTPS_PORT" -servername localhost -tls1_1 \
            -cipher 'DEFAULT:@SECLEVEL=0' </dev/null 2>&1)
  if grep -qE 'Protocol *: *TLSv1\.1' <<<"$tls11" && ! grep -q 'Cipher is (NONE)' <<<"$tls11"; then
    check S1.3 "TLS 1.1 rechazado por el servidor" rechazado aceptado
  elif grep -qiE 'alert protocol version|unsupported protocol' <<<"$tls11"; then
    check S1.3 "TLS 1.1 rechazado por el servidor" rechazado rechazado
  else
    aviso S1.3 "el openssl local no pudo ofrecer TLS 1.1; vale la revisión de la configuración (S1.4)."
  fi
  for p in $(k get pods -l app=agr-proxy-rp -o name); do
    prot=$(k exec "$p" -- nginx -T 2>/dev/null | grep -E '^ *ssl_protocols ' | head -1 | awk '{$1=""; print}' | xargs)
    check S1.4 "ssl_protocols en ${p#pod/}" "TLSv1.2 TLSv1.3;" "$prot"
  done

  red=$(c -o /dev/null -w '%{http_code} %{redirect_url}' "http://localhost:$HTTP_PORT/api/health?x=1" 2>/dev/null || true)
  check S1.5 "HTTP redirige a la misma ruta en HTTPS" "301" "${red%% *}"
  nota "Location: ${red#* }"

  hsts=0; for i in 1 2 3 4 5; do grep -qi '^strict-transport-security: max-age=31536000' "$tmp/h$i" && hsts=$((hsts + 1)); done
  check S1.6 "Respuestas HTTPS con HSTS (/, API, 404 y 413)" "5 de 5" "$hsts de 5"

  fp_srv=$(openssl s_client -connect "$NODE_IP:$HTTPS_PORT" -servername localhost </dev/null 2>/dev/null |
             openssl x509 -noout -fingerprint -sha256 2>/dev/null | cut -d= -f2)
  fp_sec=$(openssl x509 -in "$CERT" -noout -fingerprint -sha256 | cut -d= -f2)
  check S1.7 "Certificado servido = certificado del Secret" igual "$([[ -n "$fp_srv" && "$fp_srv" == "$fp_sec" ]] && echo igual || echo distinto)"
  nota "SHA-256: $fp_sec"
  check S1.8 "Tipo del Secret agr-proxy-tls" kubernetes.io/tls "$(k get secret agr-proxy-tls -o jsonpath='{.type}')"
  montaje=$(k exec deploy/agr-proxy-rp -- sh -c "mount | grep ' /etc/nginx/certs ' | awk '{print \$5}'" 2>/dev/null | head -1)
  check S1.9 "/etc/nginx/certs viene del Secret (tmpfs), no de la imagen" tmpfs "${montaje:-?}"
  en_git=$(git -C "$ROOT" ls-files 2>/dev/null | grep -cE '\.(key|crt)$' || true)
  check S1.10 "Llaves o certificados versionados en Git" 0 "${en_git:-0}"
  nota "La imagen tampoco trae la llave: lo comprueba el CI en cada build (job system, .github/workflows/ci.yml)."

  check S1.11 "GET / por HTTPS" 200 "$(code "$(url /)")"
  check S1.12 "GET /api/elections por HTTPS" 200 "$(code "$(url /api/elections)")"
  sse=$(c -N -D - -o /dev/null --max-time 3 "$(url /api/results/1/stream)" 2>/dev/null | grep -i '^content-type:' | tr -d '\r' | awk '{print $2}')
  check S1.13 "Resultados en vivo (SSE) por HTTPS" text/event-stream "${sse%%;*}"
  st=$(c -o "$tmp/login" -w '%{http_code}' -X POST -H 'Content-Type: application/json' \
         -d "{\"document\":\"$DOC_OK\",\"password\":\"$CLAVE_OK\"}" "$(url /api/auth/login)" 2>/dev/null || true)
  login_usado=1
  check S1.14 "Inicio de sesión por HTTPS (documento $DOC_OK)" 200 "$st"
  grep -qi 'token' "$tmp/login" || aviso S1.14 "la respuesta del login no trae un token."
fi

# -------------------------------------------------------------------------------------------------------------------
if quiere s2; then
  seccion "S2 · Reverse Proxy"
  expuestos=$(kubectl get svc -A --no-headers -o custom-columns=NS:.metadata.namespace,N:.metadata.name,T:.spec.type 2>/dev/null |
                awk '$3=="LoadBalancer"||$3=="NodePort"{print $1"/"$2}' | paste -sd, -)
  check S2.1 "Services alcanzables desde fuera del clúster" agora/agr-proxy-rp "${expuestos:-ninguno}"
  k get svc agr-proxy-rp --no-headers 2>/dev/null | sed 's/^/       /'
  check S2.2 "Recursos Ingress en el clúster" 0 "$(kubectl get ingress -A --no-headers 2>/dev/null | wc -l | tr -d ' ')"
  check S2.3 "Traefik instalado (k3s con --disable traefik)" 0 "$(kubectl -n kube-system get deploy traefik --no-headers 2>/dev/null | wc -l | tr -d ' ')"
  for port in 3000 8080; do
    r=$(curl -s -o /dev/null -w '%{http_code}' --max-time 3 "http://$NODE_IP:$port/" 2>/dev/null || true)
    check S2.4 "Puerto $port del nodo (web o gateway directos)" cerrado "$([[ "$r" == 000 ]] && echo cerrado || echo "abierto($r)")"
  done

  tecno=$(cat "$tmp"/h[1-5] | grep -ciE '^(server|x-powered-by|x-nextjs-[a-z-]*):' || true)
  check S2.5 "Encabezados Server, X-Powered-By o X-Nextjs-*" 0 "${tecno:-0}"
  completas=0
  for i in 1 2 3 4 5; do
    n=0
    for h in x-content-type-options x-frame-options referrer-policy permissions-policy cross-origin-opener-policy content-security-policy; do
      grep -qi "^$h:" "$tmp/h$i" && n=$((n + 1))
    done
    [[ $n -eq 6 ]] && completas=$((completas + 1))
  done
  check S2.6 "Respuestas con los 6 encabezados de seguridad" "5 de 5" "$completas de 5"
  check S2.7 "/api/admin/elections no se expone" 404 "$(status_de 4)"
  check S2.8 "Cuerpo de 1,1 MB rechazado por el proxy" 413 "$(status_de 5)"

  dns=$(kubectl -n kube-system get svc kube-dns -o jsonpath='{.spec.clusterIP}' 2>/dev/null)
  res=$(k exec deploy/agr-proxy-rp -- sh -c "grep -E '^ *resolver ' /etc/nginx/nginx.conf" 2>/dev/null | awk '{print $2}')
  check S2.9 "resolver de Nginx = DNS del clúster ($dns)" "${dns:-?}" "${res:-?}"
  ups=$(k exec deploy/agr-proxy-rp -- sh -c "grep -E '^ *server .* resolve;' /etc/nginx/nginx.conf" 2>/dev/null | awk '{print $2}' | paste -sd, -)
  check S2.10 "Destinos del proxy (FQDN del clúster)" ok \
    "$([[ "$ups" == *agr-gateway-or-headless.agora.svc.cluster.local:8080* && "$ups" == *agr-web-fr.agora.svc.cluster.local:3000* ]] && echo ok || echo "$ups")"

  # Borde segmentado (S3): el proxy solo debe alcanzar la web y el gateway. Informativo si aún no hay NetworkPolicies.
  alcanza() {  # alcanza <url> -> abierto | bloqueado
    local out; out=$(k exec deploy/agr-proxy-rp -- sh -c "wget -T 3 -q -O /dev/null '$1' 2>&1; echo rc=\$?" 2>/dev/null)
    if grep -q 'rc=0' <<<"$out" || grep -qi 'server returned error' <<<"$out"; then echo abierto; else echo bloqueado; fi
  }
  web=$(alcanza http://agr-web-fr.agora.svc.cluster.local:3000/api/health)
  auth=$(alcanza http://agr-auth-lo.agora.svc.cluster.local:8081/)
  if k get networkpolicy default-deny >/dev/null 2>&1; then
    check S2.11 "Proxy -> agr-web-fr (F21, permitido)" abierto "$web"
    check S2.12 "Proxy -> agr-auth-lo (no autorizado)" bloqueado "$auth"
  else
    aviso S2.11 "sin NetworkPolicies (k8s/policies/): proxy -> agr-web-fr $web, proxy -> agr-auth-lo $auth."
  fi
fi

# -------------------------------------------------------------------------------------------------------------------
if quiere s4; then
  seccion "S4 · Fuerza bruta contra el inicio de sesión"
  psql_auth() { k exec -i agr-auth-db-0 -c postgres -- sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At -F " " -q'; }
  restaurar() {
    psql_auth >/dev/null 2>&1 <<'SQL'
UPDATE voters SET failed_attempts = 0, locked_until = NULL WHERE document IN ('1001','1002','1003','1004','1005');
SQL
  }

  check S4.1 "externalTrafficPolicy del Service agr-proxy-rp" Local "$(k get svc agr-proxy-rp -o jsonpath='{.spec.externalTrafficPolicy}')"

  marca="s4-$(date +%s)-$RANDOM"
  c -o /dev/null "$(url "/api/health?marca=$marca")" 2>/dev/null; sleep 2
  linea=$(k logs -l app=agr-proxy-rp --tail=-1 --since=2m --prefix 2>/dev/null | grep "$marca" | head -1)
  ip_log=$(sed -E 's/^\[[^]]*\] //' <<<"$linea" | awk '{print $1}')
  nodos=" $(kubectl get nodes -o jsonpath='{range .items[*]}{range .status.addresses[?(@.type=="InternalIP")]}{.address}{" "}{end}{end}') "
  if [[ -z "$ip_log" ]]; then origen="sin-registro"
  elif [[ "$ip_log" =~ ^10\.4[23]\. ]]; then origen="ip-del-cluster"
  elif [[ "$nodos" == *" $ip_log "* ]]; then origen="ip-de-un-nodo"
  else origen="ip-del-cliente"; fi
  check S4.2 "IP que ve el proxy (sin SNAT)" ip-del-cliente "$origen"
  nota "Registro: ${linea:-—}"
  [[ "$origen" == ip-del-cliente ]] || nota "Si no es la IP del cliente: entrar por la EXTERNAL-IP del Service o por el NodePort (PUERTO=30443)."

  if [[ $login_usado -eq 1 ]]; then echo "       (20 s de espera: el login de S1 ocupó un cupo del límite por IP)"; sleep 20; fi
  restaurar

  login() {  # login <ip> <documento> <clave> -> código HTTP
    cip "$1" -o "$tmp/body" -w '%{http_code}' -X POST -H 'Content-Type: application/json' \
        -d "{\"document\":\"$2\",\"password\":\"$3\"}" "$(url /api/auth/login)" 2>/dev/null || true
  }
  paso() {  # paso <n> <ip> <documento> <clave> <esperado> <descripción>
    local s; s=$(login "$2" "$3" "$4")
    check "$1" "$6" "$5" "$s"
  }
  A="$NODE_IP"; B="$NODE_IP2"
  if [[ -n "$B" ]]; then
    echo "Ataque repartido entre las dos réplicas del proxy (A = $A, B = $B):"
    paso 1  "$A" 1001 errada     401 "A · 1001 clave errada (1.er fallo)"
    paso 2  "$A" 1001 errada     401 "A · 1001 clave errada (2.º fallo)"
    paso 3  "$A" 1001 errada     401 "A · 1001 clave errada (3.er fallo)"
    paso 4  "$B" 1001 errada     401 "B · 1001 clave errada (4.º fallo, otra réplica)"
    paso 5  "$B" 1001 errada     423 "B · 1001 5.º fallo: bloqueo compartido"
    paso 6  "$B" 1001 "$CLAVE_OK" 423 "B · 1001 clave CORRECTA durante el bloqueo"
    paso 7  "$A" 1002 errada     401 "A · 1002 (4.º intento en la réplica A)"
    paso 8  "$A" 1003 errada     401 "A · 1003 (5.º intento en la réplica A)"
    paso 9  "$A" 1004 errada     401 "A · 1004 (6.º intento en la réplica A)"
    paso 10 "$A" 1005 errada     429 "A · 1005 7.º intento seguido en A: límite por IP"
    paso 11 "$B" 1002 errada     401 "B · 1002 (4.º intento en la réplica B)"
    paso 12 "$B" 1003 errada     401 "B · 1003 (5.º intento en la réplica B)"
    paso 13 "$B" 1004 errada     401 "B · 1004 (6.º intento en la réplica B)"
    paso 14 "$B" 1005 errada     429 "B · 1005 7.º intento seguido en B: límite por IP"
    esperado_db="1001 5 t|1002 2 f|1003 2 f|1004 2 f|1005 0 f"
  else
    echo "Ataque por una sola réplica (A = $A). Con NODE_IP2 se prueba también el reparto entre réplicas."
    for i in 1 2 3 4; do paso "$i" "$A" 1001 errada 401 "1001 clave errada, intento $i"; done
    paso 5 "$A" 1001 errada      423 "1001 5.º fallo: la cuenta se bloquea"
    paso 6 "$A" 1001 "$CLAVE_OK" 423 "1001 clave CORRECTA durante el bloqueo"
    paso 7 "$A" 1002 errada      429 "7.º intento seguido, otro documento (1002)"
    paso 8 "$A" 1003 errada      429 "8.º intento seguido, otro documento (1003)"
    esperado_db="1001 5 t|1002 0 f|1003 0 f|1004 0 f|1005 0 f"
  fi

  echo "Estado en agr-auth-db (documento, intentos fallidos, bloqueada):"
  real_db=$(psql_auth <<'SQL' 2>/dev/null | paste -sd'|' -
SELECT document, failed_attempts, coalesce(locked_until > now(), false)
FROM voters WHERE document IN ('1001','1002','1003','1004','1005') ORDER BY document;
SQL
)
  tr '|' '\n' <<<"$real_db" | sed 's/^/       /'
  check S4.3 "Contadores en agr-auth-db (lo rechazado por el proxy no cuenta)" coinciden \
    "$([[ "$real_db" == "$esperado_db" ]] && echo coinciden || echo distintos)"

  echo "Respuestas 429 de /api/auth/login por réplica del proxy (últimos 3 min):"
  k logs -l app=agr-proxy-rp --since=3m --tail=-1 --prefix 2>/dev/null | grep '/api/auth/login' | grep '" 429 ' |
    sed -E 's/^\[pod\/([^/]+)\/.*/\1/' | sort | uniq -c | sed 's/^/       /'

  restaurar && nota "Cuentas 1001–1005 restauradas (failed_attempts = 0, sin bloqueo)."
fi

echo
echo "=================================================================================================================="
resumen="Resultado: $((total - fails)) de $total comprobaciones cumplen"
[[ $avisos -gt 0 ]] && resumen="$resumen · $avisos aviso(s)"
echo "$resumen."
echo "(Si en S4 aparece 401 donde se esperaba 429, pasaron más de 12 s entre intentos: vuelva a correr con SOLO=s4.)"
exit "$fails"
