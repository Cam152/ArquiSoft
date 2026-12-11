# CF2 · Service Discovery

Responsable: Miguel. Manifiestos: [`k8s/apps/`](../../k8s/apps/) (Services y variables de entorno) y
[`k8s/data/`](../../k8s/data/) (Services de las bases y del broker, de Esteban). Verificación:
[`verificar-cf2.sh`](verificar-cf2.sh).

> **Estado de la evidencia.** Los manifiestos y el script están escritos y revisados a mano, pero **todavía no se han
> aplicado ni ejecutado en un clúster**: no hay `evidencia_cf2.txt` ni resultados medidos.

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
- **No quedan IP de pods fijas** en los manifiestos de `k8s/apps/`: todas las URLs usan nombres de Service (revisado a
  mano al escribirlos; se puede comprobar con `grep -En "[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+" k8s/apps/*.yaml`, que no debe
  devolver nada).
- **Un Service por componente**, incluidos los de `k8s/data/`. Las bases usan Services *headless*
  (`clusterIP: None`): el DNS devuelve directamente la IP del único pod y el nombre sigue siendo estable aunque el pod se
  recree. Con una sola réplica por base no hace falta IP virtual.

### Lo que depende de otros

- **Proxy (Cristian).** `nginx.conf` resuelve con `resolver 127.0.0.11` (el DNS de Docker). En k3s ese resolver **no
  existe**: debe apuntar al DNS del clúster (la IP del Service `kube-dns` en `kube-system`, o el nombre
  `kube-dns.kube-system.svc.cluster.local`), y los destinos deben ser `agr-web-fr:3000` y `agr-gateway-or:8080` (o el
  Service headless del gateway). Este cambio es necesario para que CF2 funcione de extremo a extremo; está en el reparto
  del README como trabajo de Cristian («`resolver` del clúster»).
- **Namespace y Secret (Esteban).** Todo vive en `agora`, creado por `k8s/base/namespace.yaml`; los nombres cortos solo
  resuelven entre pods del mismo namespace.

## Cómo reproducir las pruebas

Requisitos: clúster k3s con AGORA desplegado en `agora` y salida a internet de los nodos (imágenes `busybox:1.28` y
`curlimages/curl`). Desde la raíz del repositorio:

```bash
kubectl -n agora get svc -o wide
kubectl -n agora get endpoints                       # IP de los pods detrás de cada Service
bash p4/cf2/verificar-cf2.sh                         # genera p4/cf2/evidencia_cf2.txt
```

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

_Pendiente de ejecutar en el clúster._ Copiar aquí, sin editar, las líneas `ANTES`/`DESPUÉS` y el resumen de
`evidencia_cf2.txt`. No se incluyen cifras ni capturas hasta tenerlas.
