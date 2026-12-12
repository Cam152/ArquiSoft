# CF1 · Replication (Hot Spare y Cold Spare)

Responsable: Miguel. Manifiestos: [`k8s/apps/`](../../k8s/apps/). Verificación: [`verificar-cf1.sh`](verificar-cf1.sh).

> **Estado de la evidencia.** La ejecución más reciente fue el 2026-12-12 a las 05:21:44 UTC, en un clúster **k3d de 3 nodos** (1 servidor + 2 agentes, sobre un
> solo equipo con WSL2; k3s v1.35.5), con las imágenes de la rama `p4/miguel`. Salida completa en
> [`evidencia_cf1_20261212T052144Z.txt`](evidencia_cf1_20261212T052144Z.txt); sus cuatro logs se preservan por separado y se incluyen abajo. Se conservaron en
> [`evidencia_cf1.txt`](evidencia_cf1.txt) y `carga_*.log` las evidencias anteriores. Todavía **no** se ha repetido en el clúster físico de dos nodos de Esteban.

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

`agr-proxy-rp` ya tiene Deployment y Service versionados por Cristian, y se observó con dos réplicas listas en el clúster.
Hay una diferencia que debe resolverse antes de aplicar la raíz: el manifiesto declara un Service `LoadBalancer` en 80/443,
pero el Service en vivo es `ClusterIP`; además, Traefik ya ocupa 80/443 en los nodos. Ver [Imágenes en GHCR](#imágenes-en-ghcr).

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
bash p4/cf1/verificar-cf1.sh               # crea evidencia_cf1_<UTC>.txt y carga_<componente>_<UTC>.log
```

Cada ejecución crea nombres nuevos con marca UTC; si el segundo coincide con un archivo existente, añade un sufijo numérico. No sobrescribe evidencias anteriores. Los logs `.log` están excluidos por la regla global de `.gitignore`; las evidencias de esta ejecución se añadieron de forma puntual, sin cambiar esa regla.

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

Medido con `verificar-cf1.sh` (detalle en [`evidencia_cf1_20261212T052144Z.txt`](evidencia_cf1_20261212T052144Z.txt)); ejecución más reciente, en k3d de 3 nodos:

| Componente | Réplicas | Pod eliminado bajo carga | Peticiones | Con error | Tasa de error | Recuperación |
|---|---|---|---|---|---|---|
| `agr-gateway-or` | 2 (Hot Spare) | 1 | 228 | 0 | 0,00 % | 10 s |
| `agr-election-lo` | 2 (Hot Spare) | 1 | 155 | 3 (sin respuesta) | 1,94 % | 27 s |
| `agr-web-fr` | 2 (Hot Spare) | 1 | 308 | 0 | 0,00 % | 14 s |
| `agr-results-lo` | 1 (una réplica) | el único | 206 | 37 (1 sin respuesta, 7 × 502, 29 × 503) | 17,96 % | 14 s |
| `agr-audit-lo` | 1 (Cold Spare) | el único | — | — | — | 17 s |

- Las 8 comprobaciones de réplicas y estrategia pasaron: seis Deployments con 2 réplicas listas, `agr-results-lo` y
  `agr-audit-lo` con exactamente 1 y estrategia `Recreate`; los 7 StatefulSets (bases y broker) con 1 réplica.
- Las réplicas de los seis servicios con Hot Spare quedaron repartidas en 2 nodos distintos (`podAntiAffinity`).
- Con gateway, election y web la carga observó 0 %, 1,94 % y 0 % de error respectivamente. `agr-auth-lo`,
  `agr-voter-lo` y `agr-vote-lo` también tienen 2 réplicas, pero no se les eliminó ningún pod. La carga fueron solo
  lecturas (`GET /elections` para gateway y election, `/api/health` para web y `GET /results/1` para results); no se
  probó la escritura de votos.
- `agr-results-lo`, con una sola réplica, tuvo 17,96 % de error. La réplica volvió a estar lista en 14 s; hubo respuestas
  502/503 y una petición sin respuesta mientras se recreaba.
- `agr-audit-lo` volvió a tener 1 réplica y `GET /admin/audit/verify` (por el gateway, con `X-API-Key`) respondió `valid: true` antes y después. **Limitación:** la
  cadena tenía 0 eventos (no se emitieron votos durante la prueba), así que no demuestra que no se pierdan eventos.
- Durante la ejecución se registró un `TLS handshake timeout` de `kubectl` al consultar el API server. No hay trazas
  correlacionadas que demuestren que ese timeout causó los 3 códigos `000` de election o los 37 errores de results.
  El resumen del script fue “Todas las comprobaciones pasaron” porque las verificaciones de recuperación terminaron;
  no significa que la carga tuviera 0 errores. En esta ejecución `agr-audit-lo` tenía 0 reinicios antes de la prueba;
  los 10 reinicios observados en una ejecución anterior no se reprodujeron y su causa sigue sin determinar.
- La ejecución fue en un solo equipo, así que los tiempos de recuperación y la tasa de error no son los de un clúster
  físico de dos nodos.

Los registros de carga archivados muestran los códigos HTTP observados por petición; la causa concreta de los códigos
`000`, `502` y `503` no se puede reconstruir solo con esos logs. El Gateway convierte fallos upstream en `502` y los
circuitos abiertos en `503`, y ambos caminos son compatibles con los códigos registrados. No se conservaron trazas
correlacionadas de Gateway y servicios que permitan decidir cuál produjo cada respuesta:

| Componente probado | Log de carga |
|---|---|
| `agr-gateway-or` | [`carga_agr-gateway-or_20261212T052144Z.log`](carga_agr-gateway-or_20261212T052144Z.log) |
| `agr-election-lo` | [`carga_agr-election-lo_20261212T052144Z.log`](carga_agr-election-lo_20261212T052144Z.log) |
| `agr-web-fr` | [`carga_agr-web-fr_20261212T052144Z.log`](carga_agr-web-fr_20261212T052144Z.log) |
| `agr-results-lo` | [`carga_agr-results-lo_20261212T052144Z.log`](carga_agr-results-lo_20261212T052144Z.log) |

## Imágenes en GHCR

El job `publish` de [`.github/workflows/ci.yml`](../../.github/workflows/ci.yml) construye y publica **10 imágenes** una tras otra: `agr-proxy-rp`, `agr-web-fr`, `agr-gateway-or`,
`agr-auth-lo`, `agr-voter-lo`, `agr-election-lo`, `agr-vote-lo`, `agr-results-lo`, `agr-audit-lo` y `agr-admin-fr`.
El broker y las bases usan imágenes oficiales; `agr-broker-as` en k3s usa `rabbitmq:3.13-management-alpine` con su
configuración en un ConfigMap (Esteban), así que no se publica.

- **Nombre:** `ghcr.io/<dueño>/<repo>/<componente>`, en minúsculas (hoy `ghcr.io/cam152/arquisoft/<componente>`), la misma
  convención que ya tenía la imagen de `agr-vote-lo`.
- **Etiquetas:** `sha-<commit completo>` (reproducible), el nombre de la rama (`p4/miguel` → `p4-miguel`) y `latest` solo en `main`.
- **Cuándo:** publica en cada `push` a `main` o a una rama `p4/*` después de que pasen las pruebas, y permite publicación manual (`workflow_dispatch`) desde cualquier rama. El run 125 de `p4/miguel` se omitió bajo la condición anterior, que solo aceptaba pushes a `main` o disparos manuales; el workflow corregido amplía la condición a `p4/*`.
- **Credenciales:** solo `GITHUB_TOKEN` con `packages: write` en ese job; ningún secreto personal ni en el repositorio.
- **Plataforma:** `linux/amd64`.
- **Uso en los Deployments:** `k8s/apps/kustomization.yaml` fija ocho imágenes en `p4-miguel` y el proxy en `main`.
  La inspección del registro confirmó que `p4-miguel` existe para las diez imágenes publicables, incluidas las ocho
  aplicaciones, el proxy y la CLI. No se encontró `:main` para ninguna de las diez; el Deployment vivo del proxy usa
  `p4-miguel`. No cambiar esa referencia ni su Service sin coordinarlo con Cristian.
- **Publicación en `main`:** la ejecución del 2026-12-12 (`main`, run 124, commit `2295cb7`) pasó sus pruebas, pero
  ejecutó el workflow antiguo y solo tuvo el job “Publicar imagen del Vote Service (GHCR)”. En esta rama, el run 125
  (`p4/miguel`) no publicó por la condición anterior; el run manual 121 sí terminó correctamente y publicó las diez
  imágenes con tags `sha-f00cc414…` y `p4-miguel`. Con la condición corregida, los próximos pushes a `p4/*` también
  publicarán si todas las dependencias de CI pasan. La publicación del workflow nuevo en `main` queda pendiente de
  integrar este workflow y verificar una ejecución de `main`.

### Comparación de digests

Comparación de los manifiestos `linux/amd64` actuales de GHCR con los `imageID` de los Pods consultados el
2026-12-12. En cada fila, los Pods mostrados usan el tag `p4-miguel`; todos los digests en ejecución difieren del digest
actual publicado para ese tag:

| Imagen | Digest publicado `p4-miguel` | Digests de los Pods en ejecución |
|---|---|---|
| `agr-audit-lo` | `fe0b1d691c5c8689f790aebb34cbfb71cc171601075a819b24159f6b80117d5e` | `8c00a9a2c3b0962fee35accda0efe4132e196669b2b7c497b734948c6bf87f4d` |
| `agr-auth-lo` | `41d225cbaa45f69ce8e1cdc53c6cb1c0e2c3bb82dcf47ffc0322125643c02f6a` | `f080150298f42ba6d7a76310590085fcb3795c06dae130937cfd4ef4b3b89420`, `bc84c6054b99da0b64fa80b0ad66d0ef8ff1edddfac63da5db73b85056837d20` |
| `agr-election-lo` | `98b8b4896d7fafa521e97b6e9e5ca3a5f81d773296f142f86a310770cd2862b5` | `d04ba15edfc0894514b6e2a4b0e405e013f72c19a01d3eadcccf641179d4a169`, `4de81da360ccbd61219eb9a87ef49cbfea086f8abe3351b8350f12dff63b12a5` |
| `agr-gateway-or` | `9b8c19c40a607436a2fa7b5f0b17b4e23957066c0aca077ab611e01a46bfb1d9` | `6691a6f8fb025603607582d7358c1bad0b85a345fcaa04576a56b27a36be4229`, `5c0094477a7d177fe7fd816dd795297cd7dd7f92ab35cdceef59349447541bcd` |
| `agr-proxy-rp` | `1286bd53ce1cc36904b024f296024b254b66049591e6b0968cc66f6480c63175` (`p4-miguel`; `main` no encontrado) | `9a7b9d90b9635a8445b535cca7720ff8827e23cf528b259f7a208f8e326c7af5` (2 Pods) |
| `agr-results-lo` | `1cc124e6737d36dea177aa8a62d6b5f89d0fb031396ba872c6de39cb0a4c2a00` | `b837d0603e774a331c1e89ae0c02de8346376886f6d23ab4e2110c21391f023f` |
| `agr-vote-lo` | `57da4ce34f3211e7916fdaea9ea3af4682636b5e500a82268d663fde8a44b9be` | `14a7c15f6bca580bc2adacf013a791405e3112ef69bee71077dbe179cc3cec05`, `789297d67dbb01066a70836d159de1a3344667747e5d990a70a8e92cd532889a` |
| `agr-voter-lo` | `160fa96052337752843a5cfb5e55a784a8186bd1f69674d40fa4630de3c0e01f` | `f4c804f4de31f083d0cac6f7de138f9e5b5fa0e1ef566b5d67d7120cedf05972`, `4810aa098405b200093c9e08197bda2502db02828d7bc9bdc0346836597e79ef` |
| `agr-web-fr` | `34f33af25003797c71354f964f6a71913f543497ea12d5f18054e1f65e17861c` | `0048ea15d3fc6c4de10bfa2b4cd3709b52915d129f146728b62c07ee2ee4e190` (2 Pods) |

Los Pods están desactualizados respecto del digest que actualmente resuelve la etiqueta mutable `p4-miguel`; algunas
réplicas del mismo Deployment incluso ejecutan digests distintos. Los Deployments de las ocho aplicaciones usan
`imagePullPolicy: IfNotPresent`, por lo que conservar imágenes en caché al reutilizar un tag mutable es una explicación
técnicamente plausible, pero el inventario por sí solo no demuestra cuándo ni por qué se obtuvo cada digest.

**Alineación segura propuesta (no ejecutada):** integrar primero el workflow que publica en `main`; confirmar que todos
los tags `sha-<commit>` requeridos existen y corresponden al commit esperado; cambiar las imágenes propias a esos tags
inmutables en una actualización revisada; desplegar de forma controlada, comprobando rollout, readiness e `imageID` de
cada Pod; conservar las referencias anteriores para rollback. Hacerlo un componente a la vez. `agr-results-lo` usa
`Recreate`, así que su actualización tiene una ventana sin réplica; el proxy requiere además coordinación con Cristian
por el tag y el Service. No se aplicó ningún manifiesto como parte de esta revisión.

## Antes de integrar a `main`

`k8s/apps/kustomization.yaml` fija ocho imágenes en `newTag: p4-miguel` y el proxy en `main`. Ninguno de los diez tags
`:main` comprobados está publicado. El run de `main` 124 todavía ejecutó el workflow antiguo, que solo publicó `agr-vote-lo`; el run 125 de
`p4/miguel` omitió `publish`, y el run manual 121 publicó las diez imágenes bajo tags de commit `f00cc414…` y de rama.
No restaurar ni aplicar tags de `main` hasta que el workflow nuevo se integre y su publicación de las diez imágenes se
verifique. La referencia del proxy y la colisión de 80/443 con Traefik deben resolverse con Cristian/infraestructura.

1. Integrar el workflow nuevo mediante el proceso normal de revisión; no cambiar todavía los tags del manifiesto.
2. En la ejecución de `main`, confirmar que el job `Publicar imágenes (GHCR)` terminó en verde y publicó las diez
   imágenes, incluidas `agr-results-lo` y `agr-proxy-rp`.
3. Comprobar en GHCR los tags `main` y `sha-<commit>` y sus digests para cada imagen antes de cambiar cualquier
   `newTag`. La referencia del proxy debe acordarse con Cristian.
4. Después de esa verificación, preparar los tags inmutables de las ocho aplicaciones propias, revisar el render de
   Kustomize y planear rollout y rollback. Esto no autoriza a aplicar manifiestos al clúster.

## Pendiente antes de entregar

| Qué | Quién / dónde |
|---|---|
| Tags `p4-miguel` existen para las imágenes de las ocho aplicaciones; sus Pods actuales no coinciden con los digests publicados | Requiere alineación controlada |
| Publicar las diez imágenes en `main` con el workflow nuevo y verificar el run | Pendiente de integrar y comprobar en `main` |
| Para desplegar en otro clúster: GHCR crea los paquetes privados, así que hay que hacerlas **públicas** en GitHub (*Packages → Package settings → Change visibility*) o crear un `imagePullSecret`, para que los nodos puedan descargarlos | Miguel, en GitHub |
| Antes de `kubectl apply -k k8s/`, ejecutar **una vez** `bash k8s/preparar-configuracion.sh`: crea el Secret `agora-credentials` (claves aleatorias, 17 claves; no sobrescribe uno existente) y el ConfigMap `agr-broker-config` desde `agr-broker-as/`. La rama de Esteban (`k8s/base` y `k8s/data`) no los incluye aunque sus StatefulSets los usan; por eso viven aquí y no se suben a Git. [`secret.example.yaml`](secret.example.yaml) solo documenta las claves | Miguel (ya escrito; ejecutar en el clúster) |
| Fijar imágenes a tags inmutables `sha-<commit>` después de confirmar publicación y digest; conservar la versión anterior como rollback | Pendiente |
| `kubectl apply -k k8s/` se aplicó en k3d en una ejecución anterior y los Deployments quedaron listos (`evidencia_cf1.txt`, sección 1); no hay registro de `kubectl apply --dry-run=server` | Hecho anteriormente |
| Resolver con Cristian/infraestructura la diferencia entre el Service `ClusterIP` vivo y el `LoadBalancer` versionado, el uso de 80/443 ya ocupados por Traefik y el tag GHCR `main` ausente | Cristian / infraestructura |
| Ejecutar `verificar-cf1.sh` en el clúster de Esteban (opcional: ya se ejecutó en k3d de 3 nodos) | Miguel |
| Investigar los 10 reinicios de `agr-audit-lo` (ver Resultados) y volver a medir la cadena con eventos reales (emitir votos antes de la prueba) | Miguel |
| Verificar y fijar tags inmutables tras publicar `main`, y coordinar el tag y Service del proxy | Miguel / Cristian |
