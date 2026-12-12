# CF2 · Service Discovery

Responsable: Miguel. Manifiestos: [`k8s/apps/`](../../k8s/apps/) (Services y variables de entorno) y
[`k8s/data/`](../../k8s/data/) (Services de las bases y del broker, de Esteban). Verificación:
[`verificar-cf2.sh`](verificar-cf2.sh).

> **Estado de la evidencia.** La ejecución completa más reciente es del 2026-12-12 a las 12:01:44 UTC en un clúster **k3d de 3 nodos** (1 servidor + 2 agentes, sobre un
> solo equipo con WSL2; k3s v1.35.5), con las imágenes de la rama `p4/miguel`. Salida completa en
> [`evidencia_cf2_20261212T120144Z.txt`](evidencia_cf2_20261212T120144Z.txt). La comprobación de Results aislada de esta sesión quedó registrada en [`evidencia_cf2_results_20261212T124550Z.txt`](evidencia_cf2_results_20261212T124550Z.txt). Se restauró [`evidencia_cf2.txt`](evidencia_cf2.txt) con la ejecución histórica anterior y se preservó una ejecución parcial previa en
> [`evidencia_cf2_20261212T052625Z_parcial.txt`](evidencia_cf2_20261212T052625Z_parcial.txt). Todavía **no** se ha repetido en el clúster físico de dos nodos de Esteban.

## Qué se implementó

Descubrimiento de servicios **del lado del servidor mediante DNS**: cada componente se publica con un Service de
Kubernetes, que tiene un nombre DNS estable y una IP virtual (ClusterIP) que no cambia mientras el Service exista.
CoreDNS resuelve el nombre y `kube-proxy` reparte las conexiones entre los pods que cumplen el selector. Los pods
pueden nacer, morir o cambiar de IP sin que ningún cliente se entere.

### Services y nombres DNS

Todos en el namespace `agora`. Desde un pod del mismo namespace basta el nombre corto; el nombre completo es
`<servicio>.agora.svc.cluster.local`.

| Service | Tipo | Puerto | Selector | Nombre DNS que usan los clientes | Clientes |
|---|---|:-:|---|---|---|
| `agr-web-fr` | ClusterIP | 3000 | `app=agr-web-fr` | `http://agr-web-fr:3000` | `agr-proxy-rp` |
| `agr-gateway-or` | ClusterIP | 8080 | `app=agr-gateway-or` | `http://agr-gateway-or:8080` | `agr-web-fr` (SSR), `agr-admin-fr`, `agr-proxy-rp`* |
| `agr-gateway-or-headless` | Headless | 8080 | `app=agr-gateway-or` | `agr-gateway-or-headless.agora.svc.cluster.local:8080` | `agr-proxy-rp` |
| `agr-proxy-rp` | `LoadBalancer` en manifiesto; `ClusterIP` en vivo | 443, 80 | `app=agr-proxy-rp` | `https://<entrada-del-proxy>` | Navegador |
| `agr-auth-lo` | ClusterIP | 8081 | `app=agr-auth-lo` | `http://agr-auth-lo:8081` | `agr-gateway-or` |
| `agr-voter-lo` | ClusterIP | 8001 | `app=agr-voter-lo` | `http://agr-voter-lo:8001` | `agr-gateway-or` |
| `agr-election-lo` | ClusterIP | 8000 | `app=agr-election-lo` | `http://agr-election-lo:8000` | `agr-gateway-or` |
| `agr-vote-lo` | ClusterIP | 8002 | `app=agr-vote-lo` | `http://agr-vote-lo:8002` | `agr-gateway-or` |
| `agr-results-lo` | ClusterIP | 8004 | `app=agr-results-lo` | `http://agr-results-lo:8004` | `agr-gateway-or` |
| `agr-audit-lo` | ClusterIP | 8005 | `app=agr-audit-lo` | `http://agr-audit-lo:8005` | `agr-gateway-or` |
| `agr-auth-db`, `agr-elections-db`, `agr-voters-db` | Headless | 5432 | `app=<nombre>` | `agr-<x>-db:5432` | su servicio (Esteban) |
| `agr-votes-db`, `agr-audit-db` | Headless | 27017 | `app=<nombre>` | `agr-<x>-db:27017` | su servicio (Esteban) |
| `agr-results-db` | Headless | 6379 | `app=agr-results-db` | `agr-results-db:6379` | `agr-results-lo` |
| `agr-broker-as` | ClusterIP | 5672, 15672 | `app=agr-broker-as` | `amqp://…@agr-broker-as:5672` | `agr-vote-lo`, `agr-results-lo`, `agr-audit-lo` |
| `agr-broker-as-headless` | Headless | 5672, 15672 | `app=agr-broker-as` | `agr-broker-as-headless.agora.svc.cluster.local` | Resolución directa al pod del broker |

\* Cristian puede apuntar el proxy a un Service *headless* aparte del gateway (RD1) con otro nombre, por ejemplo
`agr-gateway-or-headless`; no debe reemplazar el Service `agr-gateway-or`, que usan la web y la CLI.

Cada Service apunta con su selector a las etiquetas `app=<componente>` del pod template del Deployment (mismo nombre,
mismo archivo en `k8s/apps/`); `targetPort: http` apunta al puerto con nombre `http` del contenedor. Por eso el
puerto del Service (el que ve el cliente) y el del contenedor pueden cambiar sin tocar a los clientes.

### Cómo se comunican los componentes

- **Gateway → servicios.** `k8s/apps/agr-gateway-or.yaml` fija `AUTH_SERVICE_URL=http://agr-auth-lo:8081`, y de la
  misma forma las de voter, election, vote, results y audit. Son los mismos valores que `docker-compose.yml`, así que
  el código no cambia y el sistema corre igual en Docker Compose y en Kubernetes.
- **Web → gateway.** `GATEWAY_INTERNAL_URL=http://agr-gateway-or:8080`.
- **Servicios → bases y broker.** Las cadenas de conexión usan `agr-auth-db`, `agr-voters-db`, `agr-elections-db`,
  `agr-votes-db`, `agr-audit-db`, `agr-results-db` y `agr-broker-as`, con usuario y clave tomados del Secret
  `agora-credentials` (se componen con `$(VARIABLE)` en el propio manifiesto; no hay credenciales en los archivos).
- **No quedan IP de pods fijas** en los manifiestos de `k8s/apps/`: todas las URLs usan nombres de Service. Se comprueba
  con `grep -En "[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+" k8s/apps/*.yaml`, que solo devuelve `0.0.0.0` en `agr-web-fr.yaml`
  (`HOSTNAME`, la dirección en la que escucha el servidor de la web; no es un destino de conexión).
- **Un Service por componente**, incluidos los de `k8s/data/`. Las bases usan Services *headless*
  (`clusterIP: None`): el DNS devuelve directamente la IP del único pod y el nombre sigue siendo estable aunque el pod se
  recree. Con una sola réplica por base no hace falta IP virtual.

### Lo que depende de otros

- **Proxy (Cristian).** Ya está integrado: Nginx usa FQDN de Kubernetes para la web y el Service headless del gateway;
  el contenedor toma el resolver del clúster desde `/etc/resolv.conf`. La salud y un login de prueba respondieron por
  HTTPS; para esa comprobación se desactivó la validación del certificado autofirmado, que es para `localhost`. Hay una
  diferencia pendiente de despliegue: el Service versionado es `LoadBalancer` en
  80/443, pero el Service vivo es `ClusterIP` y Traefik ya ocupa esos puertos. Además, el manifiesto fija `agr-proxy-rp:main`,
  tag que no estaba publicado al auditar. Coordinar con Cristian/infraestructura antes de aplicar estos cambios.
- **Namespace y Secret (Esteban).** Todo vive en `agora`, creado por `k8s/base/namespace.yaml`; los nombres cortos solo
  resuelven entre pods del mismo namespace.

## Cómo reproducir las pruebas

Requisitos: clúster k3s con AGORA desplegado en `agora` y salida a internet de los nodos (imágenes `busybox:1.28` y
`curlimages/curl`). Desde la raíz del repositorio:

```bash
kubectl -n agora get svc -o wide
kubectl -n agora get endpoints                       # IP de los pods detrás de cada Service
bash p4/cf2/verificar-cf2.sh                         # crea p4/cf2/evidencia_cf2_<UTC>.txt
```

Cada ejecución crea un archivo con marca UTC y un sufijo si el nombre ya existe; no reemplaza evidencia anterior.

El script:

1. Lista Services, selectores y puertos, y comprueba que cada Service tenga endpoints listos.
2. Comprueba CoreDNS y resuelve cada nombre con `nslookup` desde un pod del clúster (nombre completo y nombre corto).
3. Prueba el sistema de punta a punta por nombres: login (gateway → auth), `GET /elections` (gateway → election),
   `GET /results/1` (gateway → results) y la salud de la web.
4. Reemplaza **todos** los pods (`kubectl rollout restart` de los 8 Deployments), compara las IP de los endpoints antes y
   después (deben cambiar), comprueba que la ClusterIP del gateway no cambió y repite la prueba de punta a punta.
5. Escala el gateway a 3 réplicas (el Service pasa a tener 3 endpoints sin cambiar de nombre) y lo devuelve a su valor.

Prueba manual equivalente:

```bash
kubectl -n agora run dns --rm -i --restart=Never --image=busybox:1.28 -- nslookup agr-auth-lo
kubectl -n agora get endpoints agr-auth-lo -o wide       # IP de los pods actuales
kubectl -n agora delete pod -l app=agr-auth-lo           # nuevas IP
kubectl -n agora get endpoints agr-auth-lo -o wide       # cambian; el nombre y la ClusterIP no
```

## Resultados

Medido con `verificar-cf2.sh` (detalle en [`evidencia_cf2_20261212T120144Z.txt`](evidencia_cf2_20261212T120144Z.txt)); ejecución del 2026-12-12.

- **Services y endpoints:** se listaron 18 Services; los 15 que comprueba el script (8 componentes, 6 bases y el Service
  ClusterIP del broker) tenían endpoints listos y los 8 componentes exponían su puerto esperado.
- **DNS:** CoreDNS estaba en ejecución; los 15 FQDN del script (`<servicio>.agora.svc.cluster.local`) y el nombre corto
  `agr-auth-lo` resolvieron desde pods del namespace.
- **De punta a punta antes del reemplazo:** login del votante 1001, `GET /elections` y `GET /api/health` dieron 200. No
  se capturó código para `GET /results/1`: la salida registra que el stream de `kubectl exec` se interrumpió
  (`wsarecv`) y el resultado quedó vacío. El script reportó esa comprobación como fallida; no fue una respuesta HTTP
  502/503 ni demuestra una falla de `agr-results-lo`. También hubo un `TLS handshake timeout` separado al consultar
  recursos del API server durante la misma ejecución; no se puede demostrar que fuera la causa exacta de ese corte.
- **Reemplazo de todos los pods** (`rollout restart` de los 8 Deployments): las IP de los endpoints cambiaron en los 8
  componentes y el Service `agr-gateway-or` conservó su nombre y su ClusterIP (`10.43.203.169`); las comprobaciones de
  punta a punta posteriores pasaron (login, elecciones, resultados y salud web).
- **Escalado del gateway** de 2 a 3 réplicas: el Service pasó de 2 a 3 endpoints sin cambios y las cuatro comprobaciones
  pasaron; después se restauró a 2 réplicas. Al terminar, todos los Deployments quedaron Ready.
- **Alcance:** la prueba llama a los servicios por nombre desde dentro del clúster, sin pasar por `agr-proxy-rp`; el
  proxy no forma parte del script. Se ejecutó en un solo equipo, no en el clúster físico.

El script terminó con **1 comprobación fallida** por la conexión interrumpida descrita arriba. También apareció un
`TLS handshake timeout` al consultar la ClusterIP de `agr-auth-lo`; el resto del reemplazo, las pruebas posteriores y el
escalado se completaron. No se debe interpretar el resultado global como “todas las comprobaciones pasaron”.

La comprobación posterior al reemplazo y la del gateway escalado sí obtuvieron HTTP 200 para `/results/1`. En esta
sesión, `/readyz` del API server pasó y una petición GET aislada al endpoint, desde un Pod web existente, devolvió
HTTP 200. Se registró el resultado en
[`evidencia_cf2_results_20261212T124550Z.txt`](evidencia_cf2_results_20261212T124550Z.txt). Esta consulta no cambió
recursos ni datos. No se repitió el script completo: reinicia los ocho Deployments y escala temporalmente el gateway.
