# agr-proxy-rp: Nginx como reverse proxy de AGORA (S2 · Reverse Proxy).
# Se usa el Nginx de Alpine porque trae como paquete el módulo headers-more, que
# es lo que permite quitar el encabezado Server (server_tokens solo quita la versión).
FROM alpine:3.22

RUN apk add --no-cache nginx nginx-mod-http-headers-more gettext-envsubst \
    && rm -f /etc/nginx/http.d/default.conf

# Límite de intentos de login (S4 · Esteban). R2 puede subirlo con estas variables.
# Destinos de los upstream: por defecto los nombres de Docker Compose. En k3s el
# manifiesto (k8s/apps/agr-proxy-rp.yaml) los cambia por los FQDN del clúster.
# RESOLVER no tiene valor por defecto: si no llega, se toma de /etc/resolv.conf.
ENV LOGIN_RATE=5r/m \
    LOGIN_BURST=5 \
    GATEWAY_UPSTREAM=agr-gateway-or:8080 \
    WEB_UPSTREAM=agr-web-fr:3000     INTEROP_UPSTREAM=agr-interop-io:8006

COPY nginx.conf /etc/nginx/nginx.conf.template

# 80 solo redirige a HTTPS y 443 es TLS (S1). Los certificados NO se copian a la imagen:
# se montan en /etc/nginx/certs desde p3/s1/certs (docker-compose.yml) o desde el
# Secret agr-proxy-tls (k3s).
EXPOSE 80 443

# Parada ordenada: con SIGQUIT Nginx deja de aceptar conexiones y termina las peticiones en curso (con SIGTERM las
# corta). Importa al actualizar o mover réplicas en k3s (CF1); en Docker Compose solo hace más ordenado el "down".
STOPSIGNAL SIGQUIT

# Al arrancar: comprueba que existan los certificados de S1, toma el DNS de /etc/resolv.conf si RESOLVER no llegó
# (127.0.0.11 en Docker, el DNS del clúster en k3s), reemplaza solo las seis variables propias, valida la configuración
# y deja Nginx en primer plano (así Docker y Kubernetes ven sus logs y su estado).
CMD ["/bin/sh", "-c", "[ -f /etc/nginx/certs/localhost.crt ] && [ -f /etc/nginx/certs/localhost.key ] || { echo 'Faltan los certificados de S1 (Compose: bash p3/s1/gen-certs.sh; k3s: Secret agr-proxy-tls)' >&2; exit 1; }; export RESOLVER=\"${RESOLVER:-$(awk '/^nameserver/ {print $2; exit}' /etc/resolv.conf)}\"; envsubst '${LOGIN_RATE} ${LOGIN_BURST} ${RESOLVER} ${GATEWAY_UPSTREAM} ${WEB_UPSTREAM} ${INTEROP_UPSTREAM}' < /etc/nginx/nginx.conf.template > /etc/nginx/nginx.conf && nginx -t -q && exec nginx -g 'daemon off;'"]
