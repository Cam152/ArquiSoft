# CF1 · Replication (Hot Spare y Cold Spare)

Responsable: Miguel. Manifiestos: [`k8s/apps/`](../../k8s/apps/). Verificación: [`verificar-cf1.sh`](verificar-cf1.sh).

> **Estado de la evidencia.** Ejecutado el 2026-12-12 (01:42 UTC, según la primera línea de `evidencia_cf1.txt`) en un clúster **k3d de 3 nodos** (1 servidor + 2 agentes, sobre un
> solo equipo con WSL2; k3s v1.35.5), con las imágenes de la rama `p4/miguel`. Salida completa en
> [`evidencia_cf1.txt`](evidencia_cf1.txt). Todavía **no** se ha repetido en el clúster físico de dos nodos de Esteban.

## Qué se implementó

Réplicas de los componentes con Deployments de Kubernetes, según la tabla del README principal (sección *Decisión de
arquitectura*). Kubernetes reconcilia cada Deployment: si un pod cae, crea otro hasta volver al número de réplicas.

| Componente | Archivo | Réplicas | Tipo | Estrategia de actualización | `podAntiAffinity` | PDB |
|---|---|:-:|---|---|:-:|:-:|
| `agr-web-fr` | `agr-web-fr.yaml` | 2 | Hot Spare | RollingUpdate (surge 1, unavailable 0) | sí | `minAvailable: 1` |
| `agr-gateway-or` | `agr-gateway-or.yaml` | 2 | Hot Spare | RollingUpdate (surge 1, unavailable 0) | sí | `minAvailable: 1` |
| `agr-auth-lo` | `agr-auth-lo.yaml` | 2 | Hot Spare | RollingUpdate (surge 1, unavailable 0) | sí | `minAvailable: 1` |
| `agr-voter-lo` | `agr-voter-lo.yaml` | 2 | Hot Spare | RollingUpdate (surge 1, unavailable 0) | sí | `minAvailable: 1` |
| `agr-election-lo` | `agr-election-lo.yaml` | 2 | Hot Spare | RollingUpdate (surge 1, unavailable 0) | sí | `minAvailable: 1` |
| `agr-vote-lo` | `agr-vote-lo.yaml` | 2 | Hot Spare | RollingUpdate (surge 1, unavailable 0) | sí | `minAvailable: 1` |
| `agr-results-lo` | `agr-results-lo.yaml` | **1** | Sin réplica | **Recreate** | no aplica | no |
| `agr-audit-lo` | `agr-audit-lo.yaml` | **1** | **Cold Spare** | **Recreate** | no aplica | no |
| `agr-proxy-rp` | (Cristian) | 2 | Hot Spare | — | — | — |
| Seis bases y `agr-broker-as` | `k8s/data/` (Esteban) | 1 | No se replican | — | — | — |

`agr-proxy-rp` está en la tabla del README como Hot Spare de 2 réplicas, pero su Deployment y su Service
`LoadBalancer` los escribe Cristian (Secret TLS, `resolver`, `externalTrafficPolicy`). Cuando lo haga debe seguir el mismo
patrón de estos archivos (2 réplicas, `podAntiAffinity`, `maxUnavailable: 0`).

### Por qué Hot Spare y Cold Spare

- **Hot Spare (2 réplicas activas).** Web, gateway, auth, voter, election y vote no guardan estado en el proceso: la
  sesión viaja en el JWT, el bloqueo de cuentas y la participación están en sus bases, y los eventos duplicados los
  descartan resultados y auditoría por `event_id`. Las dos réplicas atienden tráfico a la vez; si una cae, la otra ya
  está sirviendo y no hay arranque en frío.
- **Cold Spare (`agr-audit-lo`, 1 réplica).** La cadena de S5 (`seq`, `prev_hash`, `hash`) necesita **un solo escritor**: dos
  réplicas calcularían el mismo `seq` a la vez y romperían la cadena. No hay una réplica encendida de reserva; la
  "reserva fría" es el propio Deployment, que crea otro pod si el actual cae. Mientras tanto, los eventos esperan en la
  cola `audit.vote-registered` (durable) y deberían procesarse al volver: es el comportamiento esperado, que la prueba disponible no comprobó (ver [Resultados](#resultados)). La estrategia `Recreate` evita que una actualización deje dos
  escritores a la vez.
- **`agr-results-lo` (1 réplica).** Reparte los resultados en vivo por SSE desde la memoria del proceso (`hub.rs`). Con
  dos réplicas, RabbitMQ repartiría la cola entre ambas y cada navegador vería solo parte de los votos. Replicarlo
  exige repartir los eventos por Redis Pub/Sub (decisión pendiente del README). También usa `Recreate`.
- **Bases y broker.** No son servicios sin estado: replicar PostgreSQL, MongoDB, Redis o RabbitMQ requiere replicación
  propia de cada motor y queda fuera del alcance (límite documentado).

### `podAntiAffinity`

Cada Deployment con 2 réplicas lleva:

```yaml
podAntiAffinity:
  preferredDuringSchedulingIgnoredDuringExecution:
    - weight: 100
      podAffinityTerm:
        topologyKey: kubernetes.io/hostname
        labelSelector: { matchLabels: { app: <componente> } }
```

Pide al planificador que ponga las réplicas del mismo componente en **nodos distintos**, de modo que perder un nodo no
se lleve las dos. Es *preferida* y no *obligatoria* a propósito: si solo hay un nodo disponible (el otro cayó, o se
usa el plan B con un nodo) las dos réplicas se programan igual en vez de quedar en `Pending`. Con una regla obligatoria,
la caída de un nodo impediría recuperar la segunda réplica, que es justo lo que CF3 pone a prueba.

### Probes

| Componente | `startupProbe` | `readinessProbe` | `livenessProbe` | Por qué |
|---|---|---|---|---|
| `agr-auth-lo`, `agr-voter-lo` | `GET /auth/health` o `/health`, hasta 150 s | igual | igual | Spring Boot tarda en arrancar; el health no consulta la base |
| `agr-gateway-or` | — | `GET /health` | `GET /health` | |
| `agr-web-fr` | — | `GET /api/health` | `GET /api/health` | |
| `agr-audit-lo` | — | `GET /health` | `GET /health` | |
| `agr-election-lo` | TCP, hasta 150 s | `GET /health` (consulta la BD) | **TCP** | Si la BD cae, el pod sale del Service pero no se reinicia: reiniciar no arregla la BD |
| `agr-vote-lo` | — | `GET /health` (consulta Mongo, no el broker) | **TCP** | Igual: reiniciar el pod no arregla a Mongo caído |
| `agr-results-lo` | — | `GET /health` (hace ping a Redis) | **TCP** | Igual que election: el servicio ya reconecta solo |

La **readiness** saca al pod de los endpoints del Service cuando no puede atender; la **liveness** lo reinicia cuando
el proceso está colgado. Separarlas evita que una dependencia caída provoque un ciclo de reinicios en cadena.

### Recursos y despliegue

- Cada contenedor declara `requests` de CPU y memoria y `limits` de memoria (sin límite de CPU, para no estrangular
  ráfagas). Los `requests` de CPU también son la base del `HorizontalPodAutoscaler` de RD2 (Maicol).
- `maxUnavailable: 0` + `maxSurge: 1`: durante una actualización siempre hay las 2 réplicas atendiendo.
- `preStop: sleep 5` en los servicios replicados: da tiempo a que el pod salga de los endpoints antes de recibir `SIGTERM`.
- `PodDisruptionBudget` con `minAvailable: 1`: un drenaje voluntario de nodo no baja de una réplica.
- Un ajuste propio en `agr-election-lo`: `UVICORN_WORKERS=2` (la imagen usa 4). Con dos pods, 4 workers abrirían hasta 160
  conexiones a PostgreSQL (límite por defecto: 100). Si RD1/RD2 necesitan los 4 workers, hay que subir
  `max_connections` en `k8s/data/postgres.yaml` o bajar el pool.

### Imágenes

Las imágenes salen de GHCR (`ghcr.io/cam152/arquisoft/<componente>`), publicadas por
[`.github/workflows/ci.yml`](../../.github/workflows/ci.yml); ver [sección GHCR](#imágenes-en-ghcr).

## Cómo reproducir las pruebas

Requisitos: clúster k3s con AGORA desplegado en el namespace `agora`, `kubectl` apuntando a él y salida a internet de
los nodos (el generador de carga es el pod `curlimages/curl`). Desde la raíz del repositorio:

```bash
bash k8s/preparar-configuracion.sh         # una vez: Secret agora-credentials y ConfigMap agr-broker-config
kubectl apply -k k8s/                      # o kubectl kustomize k8s/ | kubectl apply -f -
kubectl -n agora get deploy,pods -o wide   # réplicas y nodos
bash p4/cf1/verificar-cf1.sh               # genera p4/cf1/evidencia_cf1.txt y p4/cf1/carga_*.log
```

El script comprueba las réplicas contra la tabla, que las bases tengan una sola réplica, el reparto entre nodos y,
con carga continua desde dentro del clúster, elimina un pod de `agr-gateway-or`, `agr-election-lo` y `agr-web-fr`
midiendo errores y tiempo de recuperación. Después elimina el pod de `agr-results-lo` y el de `agr-audit-lo` y
comprueba que la cadena de auditoría sigue válida (`GET /admin/audit/verify`).

Prueba manual equivalente:

```bash
kubectl -n agora delete pod -l app=agr-gateway-or --field-selector=status.phase=Running --wait=false
kubectl -n agora get pods -l app=agr-gateway-or -w
```

## Resultados

Medido con `verificar-cf1.sh` (detalle en [`evidencia_cf1.txt`](evidencia_cf1.txt)); única ejecución, en k3d de 3 nodos:

| Componente | Réplicas | Pod eliminado bajo carga | Peticiones | Con error | Tasa de error | Recuperación |
|---|---|---|---|---|---|---|
| `agr-gateway-or` | 2 (Hot Spare) | 1 | 290 | 0 | 0,00 % | 10 s |
| `agr-election-lo` | 2 (Hot Spare) | 1 | 267 | 0 | 0,00 % | 16 s |
| `agr-web-fr` | 2 (Hot Spare) | 1 | 311 | 0 | 0,00 % | 14 s |
| `agr-results-lo` | 1 (una réplica) | el único | 213 | 36 (8 × 502, 27 × 503, 1 sin respuesta) | 16,90 % | 13 s |
| `agr-audit-lo` | 1 (Cold Spare) | el único | — | — | — | 32 s |

- Las 8 comprobaciones de réplicas y estrategia pasaron: seis Deployments con 2 réplicas listas, `agr-results-lo` y
  `agr-audit-lo` con exactamente 1 y estrategia `Recreate`; los 7 StatefulSets (bases y broker) con 1 réplica.
- Las réplicas de los seis servicios con Hot Spare quedaron repartidas en 2 nodos distintos (`podAntiAffinity`).
- Con los tres servicios de 2 réplicas que se probaron (gateway, election y web) la carga no vio errores. `agr-auth-lo`,
  `agr-voter-lo` y `agr-vote-lo` también tienen 2 réplicas, pero no se les eliminó ningún pod. La carga fueron solo
  lecturas (`GET /elections` para gateway y election, `/api/health` para web y `GET /results/1` para results); no se
  probó la escritura de votos.
- `agr-results-lo`, con una sola réplica, sí tuvo errores: 16,90 %. La réplica volvió a estar lista en 13 s, pero en
  `carga_agr-results-lo.log` los errores se extienden unos 17 s entre el primero y el último (marcas de tiempo `1797039902`
  a `1797039919`), con respuestas 200 intercaladas al final; no se investigó a qué se debe esa diferencia.
- `agr-audit-lo` volvió a tener 1 réplica y `GET /admin/audit/verify` (por el gateway, con `X-API-Key`) respondió `valid: true` antes y después. **Limitación:** la
  cadena tenía 0 eventos (no se emitieron votos durante la prueba), así que no demuestra que no se pierdan eventos.
- **Observación sin investigar:** en la lista de pods, `agr-audit-lo` mostraba 10 reinicios a los 26 min de vida
  (`RESTARTS 10`), el resto 0. No se ha determinado la causa; hay que revisar `kubectl -n agora logs <pod> --previous` y
  los probes de ese servicio.
- La ejecución fue en un solo equipo, así que los tiempos de recuperación y la tasa de error no son los de un clúster
  físico de dos nodos.

## Imágenes en GHCR

El job `publish` de `ci.yml` (un solo job, un solo check por rama) construye y publica **10 imágenes** una tras otra: `agr-proxy-rp`, `agr-web-fr`, `agr-gateway-or`,
`agr-auth-lo`, `agr-voter-lo`, `agr-election-lo`, `agr-vote-lo`, `agr-results-lo`, `agr-audit-lo` y `agr-admin-fr`.
El broker y las bases usan imágenes oficiales; `agr-broker-as` en k3s usa `rabbitmq:3.13-management-alpine` con su
configuración en un ConfigMap (Esteban), así que no se publica.

- **Nombre:** `ghcr.io/<dueño>/<repo>/<componente>`, en minúsculas (hoy `ghcr.io/cam152/arquisoft/<componente>`), la misma
  convención que ya tenía la imagen de `agr-vote-lo`.
- **Etiquetas:** `sha-<commit completo>` (reproducible), el nombre de la rama (`p4/miguel` → `p4-miguel`) y `latest` solo en `main`.
- **Cuándo:** en cada `push` a `main`, solo si pasan todas las pruebas del flujo (en las ramas `p4/*` el job aparece como *Skipped*, igual que en las de los demás). Para publicar desde una rama: *Actions → CI/CD → Run workflow* y elegir la rama (`p4/miguel` publica la etiqueta `p4-miguel`).
- **Credenciales:** solo `GITHUB_TOKEN` con `packages: write` en ese job; ningún secreto personal ni en el repositorio.
- **Plataforma:** `linux/amd64`.
- **Uso en los Deployments:** los manifiestos de `k8s/apps/` declaran la imagen con la etiqueta `main` y
  `k8s/apps/kustomization.yaml` la sustituye con `images: newTag`. **Estado actual en esta rama: `p4-miguel`**, la etiqueta
  con la que se publicaron las imágenes que usaron las pruebas (columna `IMAGES` de `evidencia_cf1.txt`). Antes de integrar a
  `main` debe volver a `main` (ver [Antes de integrar a `main`](#antes-de-integrar-a-main)). Para fijar una versión
  reproducible: `cd k8s/apps && kustomize edit set image ghcr.io/cam152/arquisoft/agr-auth-lo=ghcr.io/cam152/arquisoft/agr-auth-lo:sha-<commit>`.

## Antes de integrar a `main`

`k8s/apps/kustomization.yaml` fija las ocho imágenes en `newTag: p4-miguel` para las pruebas de esta rama. En `main` esa
etiqueta no existe: el job `publish` de `main` publica `main`, `latest` y `sha-<commit>`. Pasos, en este orden:

1. Restaurar la etiqueta (desde la raíz del repositorio, Git Bash):
   `sed -i 's/newTag: p4-miguel/newTag: main/' k8s/apps/kustomization.yaml`
2. Comprobar que no queda ninguna: `grep -c "p4-miguel" k8s/apps/kustomization.yaml` debe dar `0`, y
   `kubectl kustomize k8s/ | grep "image: ghcr.io"` debe mostrar las ocho imágenes con `:main`.
3. Tras el merge, comprobar que el job "Publicar imágenes (GHCR)" de `main` termina en verde (incluida `agr-results-lo`),
   porque hasta entonces `:main` no existe y los pods quedarían en `ImagePullBackOff`.

## Pendiente antes de entregar

| Qué | Quién / dónde |
|---|---|
| Imágenes de la rama: publicadas con la etiqueta `p4-miguel` y descargadas por los nodos de k3d (`evidencia_cf1.txt`, sección 1) | Hecho |
| Para desplegar en otro clúster: GHCR crea los paquetes privados, así que hay que hacerlas **públicas** en GitHub (*Packages → Package settings → Change visibility*) o crear un `imagePullSecret`, para que los nodos puedan descargarlos | Miguel, en GitHub |
| Antes de `kubectl apply -k k8s/`, ejecutar **una vez** `bash k8s/preparar-configuracion.sh`: crea el Secret `agora-credentials` (claves aleatorias, 17 claves; no sobrescribe uno existente) y el ConfigMap `agr-broker-config` desde `agr-broker-as/`. La rama de Esteban (`k8s/base` y `k8s/data`) no los incluye aunque sus StatefulSets los usan; por eso viven aquí y no se suben a Git. [`secret.example.yaml`](secret.example.yaml) solo documenta las claves | Miguel (ya escrito; ejecutar en el clúster) |
| Etiqueta de imagen para probar una rama `p4/*`: `kustomize edit set image <imagen>=<imagen>:p4-<nombre>` en cada componente, o la etiqueta `sha-<commit>` (ver [Antes de integrar a `main`](#antes-de-integrar-a-main) para revertirla) | Hecho en esta rama |
| `kubectl apply -k k8s/` se aplicó en k3d y los Deployments quedaron listos (`evidencia_cf1.txt`, sección 1); no hay registro de `kubectl apply --dry-run=server` | Hecho |
| Deployment y Service del proxy (CF1: 2 réplicas, `podAntiAffinity`) | Cristian |
| Ejecutar `verificar-cf1.sh` en el clúster de Esteban (opcional: ya se ejecutó en k3d de 3 nodos) | Miguel |
| Investigar los 10 reinicios de `agr-audit-lo` (ver Resultados) y volver a medir la cadena con eventos reales (emitir votos antes de la prueba) | Miguel |
| Restaurar la etiqueta `main` en `k8s/apps/kustomization.yaml`: ver [Antes de integrar a `main`](#antes-de-integrar-a-main) | Miguel, antes del PR |
