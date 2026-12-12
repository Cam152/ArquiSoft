#!/usr/bin/env bash
# p4/seguridad/crear-secret-tls.sh · S1 en k3s (Cristian)
#
# Crea o actualiza en el clúster el Secret agr-proxy-tls (tipo kubernetes.io/tls) que monta agr-proxy-rp en
# /etc/nginx/certs. El certificado y la llave NO se versionan (.gitignore: *.crt y *.key) y el Secret NO está en k8s/:
# se crea en el clúster, igual que agora-credentials (k8s/preparar-configuracion.sh).
#
# Uso, desde la raíz del repositorio, con kubectl apuntando al clúster y antes de `kubectl apply -k k8s/`:
#
#   bash p4/seguridad/crear-secret-tls.sh
#       Usa el certificado de desarrollo del P3 (p3/s1/certs/; lo genera con p3/s1/gen-certs.sh si falta).
#       SAN: localhost, 127.0.0.1 y ::1. Para entrar por la IP de un nodo sin error de nombre, las pruebas usan
#       curl --resolve localhost:443:<IP del nodo> (ver verificar-borde-k8s.sh).
#
#   NODE_IPS="100.101.1.10 100.101.1.11" bash p4/seguridad/crear-secret-tls.sh
#       Genera en p4/seguridad/certs/ un certificado nuevo que además incluye las IP de los nodos, para abrir
#       https://<IP del nodo> en el navegador sin error de nombre. El aviso de "no confiable" sigue: es autofirmado.
#
# Variables: NS (agora), SECRET (agr-proxy-tls), NODE_IPS, CERT_DAYS (365), FORCE=1 (regenera el de NODE_IPS).
# Después de cambiar el certificado: kubectl -n agora rollout restart deployment/agr-proxy-rp
# (Nginx lee el certificado al arrancar).
set -euo pipefail
export MSYS_NO_PATHCONV=1   # Git Bash en Windows: no convertir rutas

NS="${NS:-agora}"
SECRET="${SECRET:-agr-proxy-tls}"
DAYS="${CERT_DAYS:-365}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

for cmd in kubectl openssl; do
  command -v "$cmd" >/dev/null 2>&1 || { echo "ERROR: falta $cmd en el PATH." >&2; exit 1; }
done

if [[ -z "${NODE_IPS:-}" ]]; then
  DIR="$ROOT/p3/s1/certs"
  [[ -f "$DIR/localhost.crt" && -f "$DIR/localhost.key" ]] || bash "$ROOT/p3/s1/gen-certs.sh"
else
  DIR="$ROOT/p4/seguridad/certs"
  if [[ ! -f "$DIR/localhost.crt" || "${FORCE:-0}" == 1 ]]; then
    mkdir -p "$DIR"
    SAN="DNS:localhost,IP:127.0.0.1,IP:::1"
    for ip in $NODE_IPS; do SAN="$SAN,IP:$ip"; done
    CONF=$(mktemp); trap 'rm -f "$CONF"' EXIT
    cat >"$CONF" <<EOF
[req]
distinguished_name = dn
x509_extensions    = v3
prompt             = no

[dn]
C  = CO
O  = AGORA (desarrollo)
CN = localhost

[v3]
subjectAltName   = $SAN
basicConstraints = critical,CA:FALSE
keyUsage         = critical,digitalSignature,keyEncipherment
extendedKeyUsage = serverAuth
EOF
    echo "Generando certificado con SAN $SAN en $DIR ..."
    openssl req -x509 -newkey rsa:2048 -nodes -sha256 -days "$DAYS" -config "$CONF" \
      -keyout "$DIR/localhost.key.tmp" -out "$DIR/localhost.crt.tmp"
    mv -f "$DIR/localhost.key.tmp" "$DIR/localhost.key"
    mv -f "$DIR/localhost.crt.tmp" "$DIR/localhost.crt"
    chmod 600 "$DIR/localhost.key" 2>/dev/null || true
  fi
fi

# La llave y el certificado deben ser un par antes de subirlos.
key_pub=$(openssl pkey -in "$DIR/localhost.key" -pubout | openssl dgst -sha256)
crt_pub=$(openssl x509 -in "$DIR/localhost.crt" -noout -pubkey | openssl dgst -sha256)
[[ "$key_pub" == "$crt_pub" ]] || { echo "ERROR: la llave y el certificado de $DIR no son un par." >&2; exit 1; }

kubectl get namespace "$NS" >/dev/null 2>&1 || kubectl create namespace "$NS"

# create --dry-run | apply: crea el Secret o lo reemplaza sin error si ya existe (idempotente).
kubectl -n "$NS" create secret tls "$SECRET" --cert="$DIR/localhost.crt" --key="$DIR/localhost.key" \
  --dry-run=client -o yaml | kubectl apply -f -
kubectl -n "$NS" label secret "$SECRET" app=agr-proxy-rp app.kubernetes.io/part-of=agora --overwrite >/dev/null

echo
echo "Secret $NS/$SECRET listo (tipo kubernetes.io/tls) con el certificado de $DIR:"
openssl x509 -in "$DIR/localhost.crt" -noout -subject -dates -fingerprint -sha256 -ext subjectAltName
echo
echo "La llave no está en Git ni en la imagen. Si el proxy ya corría: kubectl -n $NS rollout restart deployment/agr-proxy-rp"
