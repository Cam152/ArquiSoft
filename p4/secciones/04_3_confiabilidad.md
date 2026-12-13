<!-- Nota del borrador de Miguel (antes al inicio de p4_1b.md), conservada para el editor:
> **Estado del documento.** Esta versión contiene solo las secciones de Miguel: la estructura C&C (3.1) y los escenarios
> **CF1** y **CF2** (4.3). Las demás secciones (equipo, sistema, despliegue, capas, descomposición, seguridad,
> rendimiento, CF3, CF4 e IO1) las escriben sus responsables y Esteban consolida el documento; si su rama ya tiene
> `artifacts/p4_1b.md`, hay que copiar los bloques marcados con `INICIO` y `FIN` en el lugar que corresponde.
> Las ejecuciones completas más recientes de CF1 y CF2 se tomaron el 2026-12-12 (UTC; CF1 a las 05:21:44 y CF2 a las
> 12:01:44) en un clúster **k3d de 3 nodos en un solo equipo** (no en el clúster físico de dos nodos). Sus salidas
> fechadas están en `p4/cf1/evidencia_cf1_20261212T052144Z.txt` y `p4/cf2/evidencia_cf2_20261212T120144Z.txt`.
> La consulta GET aislada posterior a Results (`HTTP 200`, sin cambios de recursos o datos) está en
> `p4/cf2/evidencia_cf2_results_20261212T124550Z.txt`.
-->

<!-- INICIO sección Miguel: 4.3 Confiabilidad · CF1 y CF2 -->

### 4.3 Confiabilidad

El Prototipo 4 responde a cuatro escenarios de confiabilidad. 

| # | Problema en el Prototipo 3 | Patrón | Dónde se implementa |
|---|---|---|---|
| CF1 | Cada componente era un único contenedor: si caía, el servicio se perdía hasta que Docker lo reiniciaba | **Replication** (Hot y Cold Spare) | `k8s/apps/` (Deployments) |
| CF2 | Los contenedores se encontraban por el DNS de Docker de un solo equipo | **Service Discovery** | `k8s/apps/` y `k8s/data/` (Services) y CoreDNS |

#### 4.3.1 Escenarios de confiabilidad

**CF1 · Replication**

| Parte | Descripción |
|---|---|
| **Fuente** | Una falla interna del sistema: el proceso de un componente se cuelga o termina, o se pierde su pod (por ejemplo, por una actualización o un desalojo). |
| **Estímulo** | El pod de `agr-gateway-or`, `agr-election-lo` o `agr-web-fr` deja de existir mientras los votantes usan el sistema. En `agr-audit-lo` y `agr-results-lo`, que tienen una sola réplica, cae su único pod. |
| **Artefacto** | Los Deployments de `k8s/apps/` y los Services que apuntan a ellos. |
| **Entorno** | Operación normal con carga de lecturas continua. |
| **Respuesta** | Se espera que, en los componentes con dos réplicas, la restante continúe atendiendo mientras el Service retira el pod caído y el Deployment crea el reemplazo. `podAntiAffinity` intenta ubicarlo en otro nodo. En `agr-audit-lo` el Deployment crea otro pod. **Comportamiento esperado:** los eventos publicados mientras tanto deberían permanecer en la cola durable `audit.vote-registered` y procesarse al volver el servicio. **Lo comprobado** está en la medida de la respuesta: el pod se recuperó y `audit verify` dio `valid`, pero con 0 eventos en la cadena, así que la ausencia de pérdida de eventos no se verificó. |
| **Medida de la respuesta** | Por componente: tasa de error durante la falla y segundos hasta recuperar las réplicas (`p4/cf1/verificar-cf1.sh`). Para `agr-audit-lo`: eventos perdidos (debe ser 0) y resultado de `audit verify` tras la recuperación (debe ser `valid`). **Resultado más reciente (k3d, 3 nodos, 2026-12-12 05:21:44Z):** con 2 réplicas, eliminar un pod bajo carga de lecturas dio 0 % de error en `agr-gateway-or` (228 peticiones, recuperación 10 s), 1,94 % en `agr-election-lo` (3 de 155 sin respuesta, 27 s) y 0 % en `agr-web-fr` (308, 14 s); no se eliminó ningún pod de auth, voter ni vote. `agr-results-lo`, con una sola réplica, dio 17,96 % de error (37 de 206: 1 sin respuesta, 7 respuestas 502 y 29 respuestas 503; la réplica volvió en 14 s). `agr-audit-lo` volvió a tener 1 réplica en 17 s y `audit verify` respondió `valid`, **pero con 0 eventos en la cadena**, por lo que no se midió la pérdida de eventos. Se registró un timeout TLS de `kubectl` al consultar el API server, pero no hay evidencia correlacionada para atribuirle los errores HTTP ni los códigos 000 de la carga. El resumen del script indicó recuperación correcta; no equivale a carga sin errores. |

**CF2 · Service Discovery**

| Parte | Descripción |
|---|---|
| **Fuente** | El sistema de orquestación: una actualización, un reemplazo de pods o un cambio del número de réplicas. |
| **Estímulo** | Todos los pods se reemplazan (cambian sus IP) y el gateway pasa de 2 a 3 réplicas, sin cambiar ninguna configuración. |
| **Artefacto** | Los Services y sus nombres DNS (`agr-auth-lo:8081`, `agr-gateway-or:8080`, etc.), las URLs internas de los Deployments y CoreDNS. |
| **Entorno** | Operación normal. |
| **Respuesta** | **Comportamiento esperado:** los clientes siguen llamando por nombre; CoreDNS mantiene la resolución y los endpoints del Service se actualizan al reemplazarse pods. Las comprobaciones de login, elecciones y resultados deberían seguir respondiendo de punta a punta. |
| **Medida de la respuesta** | Nombres que resuelven (N de N, `nslookup` desde un pod); IP de endpoints antes y después (deben cambiar); ClusterIP del gateway antes y después (debe ser igual); comprobaciones de login, `GET /elections` y `GET /results/1` por nombre antes y después (`p4/cf2/verificar-cf2.sh`). **Resultado (k3d, 3 nodos, 2026-12-12 12:01:44Z):** 15 FQDN y el nombre corto `agr-auth-lo` resolvieron; tras reemplazar los 8 Deployments, las IP de endpoints cambiaron y la ClusterIP del gateway se conservó. Las cuatro comprobaciones pasaron después del reemplazo y también al escalar a 3 réplicas, luego restauradas a 2. Antes del reemplazo, `GET /results/1` no capturó código: el stream de `kubectl exec` se interrumpió (`wsarecv`) y el código quedó vacío. Hubo además un `TLS handshake timeout` separado durante otra consulta al API. El script terminó con 1 comprobación fallida; no fue un 502/503 de Results. En una consulta aislada posterior, después de que `/readyz` pasó, el GET devolvió HTTP 200; no se repitió CF2 completo. |

#### 4.3.2 Tácticas arquitectónicas aplicadas

Se clasifican según las categorías de disponibilidad (detectar fallas, recuperarse de ellas y prevenirlas) y de
modificabilidad (retrasar el enlace) de Bass, Clements y Kazman.

| Escenario | Táctica | Categoría | Cómo se aplica en AGORA |
|---|---|---|---|
| CF1 | **Active Redundancy (Hot Spare)** | Recuperarse | Seis componentes con 2 réplicas para mantener capacidad durante el reemplazo. La prueba observó interrupciones en election; la redundancia no equivale a disponibilidad sin errores. |
| CF1 | **Spare (Cold Spare)** | Recuperarse | `agr-audit-lo`: el Deployment recrea el pod caído; un único escritor protege la cadena de S5. |
| CF1 | **Ping/Echo y Heartbeat** | Detectar | `readinessProbe` y `livenessProbe` consultan `/health` (o el puerto TCP) de cada pod cada 5–15 s. |
| CF1 | **Removal from Service** | Prevenir | Un pod que no pasa la readiness sale de los endpoints y no recibe tráfico; el `PodDisruptionBudget` impide drenajes voluntarios que dejen menos de una réplica. |
| CF1 | **Redundancia en nodos distintos** | Prevenir | `podAntiAffinity` reparte las réplicas entre nodos para que un nodo caído no se lleve a las dos. |
| CF1 | **Despliegue sin corte (actualización continua)** | Prevenir | `RollingUpdate` con `maxUnavailable: 0` actualiza sin bajar de las réplicas deseadas; `Recreate` en los componentes de un solo escritor o consumidor. |
| CF2 | **Defer Binding (en tiempo de ejecución)** | Modificabilidad | Los clientes enlazan con el nombre del Service en cada conexión, no con una IP fijada al desplegar. |
| CF2 | **Use an Intermediary** | Modificabilidad | El Service (ClusterIP) y CoreDNS desacoplan al cliente de los pods concretos. |

#### 4.3.3 Patrones arquitectónicos aplicados

**CF1 · Replication (Hot Spare y Cold Spare)**

- **Implementación.** Un archivo por componente en `k8s/apps/` (Deployment, Service y `PodDisruptionBudget` para los
  replicados), todos con `kustomization.yaml` y enlazados desde `k8s/kustomization.yaml`.

| Componente | Réplicas | Tipo | Estrategia | Probes |
|---|:-:|---|---|---|
| `agr-web-fr` | 2 | Hot Spare | RollingUpdate | readiness y liveness HTTP |
| `agr-gateway-or` | 2 | Hot Spare | RollingUpdate | readiness y liveness HTTP |
| `agr-auth-lo`, `agr-voter-lo` | 2 | Hot Spare | RollingUpdate | startup, readiness y liveness HTTP |
| `agr-election-lo` | 2 | Hot Spare | RollingUpdate | readiness HTTP (consulta la BD); liveness TCP |
| `agr-vote-lo` | 2 | Hot Spare | RollingUpdate | readiness HTTP; liveness TCP |
| `agr-results-lo` | 1 | Sin réplica | Recreate | readiness HTTP (ping a Redis); liveness TCP |
| `agr-audit-lo` | 1 | Cold Spare | Recreate | readiness y liveness HTTP |

- **Por qué esas réplicas.** Los componentes con dos réplicas no guardan estado en el proceso: la sesión viaja en el JWT,
  el bloqueo de cuentas y la participación están en sus bases, y los eventos duplicados se descartan por `event_id`.
  `agr-results-lo` no se replica porque reparte los resultados en vivo por SSE desde la memoria del proceso (`hub.rs`):
  con dos réplicas, cada navegador vería solo parte de los votos. `agr-audit-lo` necesita un solo escritor para no romper
  la cadena de hashes. Las bases y el broker no se replican como servicios sin estado.
- **Configuración relevante.** `RollingUpdate` con `maxSurge: 1` y `maxUnavailable: 0` en los seis componentes replicados
  (siempre hay dos réplicas atendiendo durante una actualización); `preStop: sleep 5` para que el pod salga de los
  endpoints antes de recibir `SIGTERM`; `PodDisruptionBudget` con `minAvailable: 1`; `requests` de CPU y memoria y `limits`
  de memoria en cada contenedor; `UVICORN_WORKERS=2` en `agr-election-lo` (la imagen usa 4 y, con dos pods, abrirían hasta
  160 conexiones a PostgreSQL, cuyo límite por defecto es 100). Las imágenes son las de GHCR
  (`ghcr.io/cam152/arquisoft/<componente>`), publicadas por el job `publish` de `.github/workflows/ci.yml`.
- **Ubicación.** `podAntiAffinity` preferida (`kubernetes.io/hostname`): reparte las réplicas entre nodos y no impide
  programarlas juntas cuando queda un solo nodo.
- **Verificación.** `p4/cf1/verificar-cf1.sh` (réplicas, reparto entre nodos, eliminación de pods bajo carga y
  recuperación). **Ejecutado en k3d (3 nodos); ver [`p4/cf1/evidencia_cf1_20261212T052144Z.txt`](../cf1/evidencia_cf1_20261212T052144Z.txt) y el detalle en [`p4/cf1/README.md`](../cf1/README.md).** Los 10 reinicios de `agr-audit-lo` observados en una ejecución anterior no se reprodujeron en la última; la causa original sigue sin determinar.
- **Riesgos que quedan.** (a) `agr-results-lo`, `agr-audit-lo`, las bases y el broker siguen siendo puntos únicos de
  falla: mientras se recrean, sus funciones no están disponibles (los eventos deberían esperar en el broker; no se probó con eventos). (b) Con la afinidad
  preferida, tras perder un nodo las dos réplicas pueden quedar juntas en el que sobrevive. (c) La primera vez que
  arranca `agr-auth-lo` con dos réplicas a la vez, el sembrado de votantes puede ejecutarse dos veces; una réplica falla
  y se reinicia, y el estado final es correcto (en la ejecución de k3d no se observó: `agr-auth-lo` tuvo 0 reinicios). (d) `kube-proxy` balancea por conexión: una conexión persistente del
  gateway a un servicio se queda en una réplica.

**CF2 · Service Discovery**

En la ejecución completa del 2026-12-12 12:01:44Z se completaron el reemplazo de los 8 Deployments, las comprobaciones
posteriores y el escalado del gateway a 3 réplicas con restauración a 2. Antes del reemplazo, `kubectl exec` perdió la
conexión con el API server durante `GET /results/1` y el código HTTP quedó vacío; por eso el script acabó con una
comprobación fallida. También hubo un `TLS handshake timeout` al consultar la ClusterIP de `agr-auth-lo`.

- **Implementación.** Un Service `ClusterIP` por componente (`k8s/apps/`) y Services *headless* para las bases
  (`k8s/data/`), con el selector `app=<componente>` y el puerto con nombre `http`. Las URLs internas son nombres de
  Service: `AUTH_SERVICE_URL=http://agr-auth-lo:8081` y equivalentes en el gateway, `GATEWAY_INTERNAL_URL` en la web y
  `agr-<x>-db` / `agr-broker-as` en las cadenas de conexión. Son los mismos valores de `docker-compose.yml`, así que el
  código no cambió y el sistema sigue corriendo con Docker Compose.
- **Verificación.** `p4/cf2/verificar-cf2.sh` (Services y endpoints, `nslookup` desde un pod, prueba de punta a punta,
  reemplazo de todos los pods con comparación de IP, y escalado del gateway). **Ejecutado en k3d (3 nodos); ver [`p4/cf2/evidencia_cf2_20261212T120144Z.txt`](../cf2/evidencia_cf2_20261212T120144Z.txt) y el detalle en [`p4/cf2/README.md`](../cf2/README.md).**
- **Riesgos que quedan.** La configuración versionada del proxy ya usa FQDN de Kubernetes y el resolver del
  clúster; la salud y un login por HTTPS se comprobaron en vivo con la validación TLS desactivada porque el certificado
  autofirmado es para `localhost`.
  Los nombres cortos solo funcionan dentro del namespace `agora`. Un cliente que cachea el DNS por mucho tiempo vería la
  IP vieja; en AGORA los clientes llaman a la ClusterIP del Service, que no cambia, y solo los Services *headless* de
  las bases devuelven IP de pods.

<!-- FIN sección Miguel: 4.3 -->

<!-- Espacio para CF3 (Esteban) y CF4 (David). Une la sección: Camilo (PLAN_P4 §4.2). Cada escenario con la plantilla
     del PLAN_P4 §4.3: título, tabla de Bass (Fuente, Estímulo, Artefacto, Entorno, Respuesta, Medida numérica),
     tácticas con su nombre en Bass, patrón (qué es y dónde está en AGORA), evidencia (figura numerada con el comando)
     y resultado contra la medida. La carga constante para CF1, CF3 y CF4 es p4/perf/r5-steady.js; las fallas se marcan
     con p4/perf/mark.sh y make_charts.py dibuja los errores por segundo (p4/perf/README.md). -->

#### Evidencias de C3 y C4

<!-- Capturas que ya estaban en p4/cf3/capturas/ y p4/cf4/capturas/ (READMEs de cada carpeta). Las agregó Maicol para
     que el documento las muestre; los escenarios C3 y C4 (tabla de Bass, tácticas, patrón y resultado) siguen
     pendientes de Esteban y David, y estas figuras se pueden mover a su lugar cuando estén. -->

_(pendiente: Esteban y David; escenarios C3 y C4)_

<figure class="shot"><img src="../cf3/capturas/capturas01-cluster-nodos.png" alt="Evidencia"><figcaption>Figura 1. C3 · Los dos nodos del clúster en estado Ready. Comando: <code>kubectl get nodes -o wide</code>.</figcaption></figure>

<figure class="shot"><img src="../cf3/capturas/capturas02-statefulsets-pvc.png" alt="Evidencia"><figcaption>Figura 2. C3 · StatefulSets del namespace agora y sus PVC vinculados (Bound). Comandos: <code>kubectl get statefulsets -n agora</code> y <code>kubectl get pvc -n agora</code>.</figcaption></figure>

<figure class="shot"><img src="../cf3/capturas/capturas03-comunicacion-nodos.png" alt="Evidencia"><figcaption>Figura 3. C3 · Un pod en agora-worker llega a agr-auth-db, en el otro nodo, por el nombre de su Service. Comando: <code>kubectl exec -n agora netcheck-worker -- nc -zv -w 5 agr-auth-db 5432</code>.</figcaption></figure>

<figure class="shot"><img src="../cf4/capturas/01c-pruebas-cf4.png" alt="Evidencia"><figcaption>Figura 4. C4 · Las 12 pruebas del circuit breaker dentro de <code>npm test</code> de agr-gateway-or (47/47).</figcaption></figure>

<figure class="shot"><img src="../cf4/capturas/02-servicio-congelado-y-circuito-abierto.png" alt="Evidencia"><figcaption>Figura 5. C4 · Con agr-election-lo congelado, 5 peticiones tardan ≈ 5 s y después el gateway responde 503 en 20–35 ms con el circuito abierto. Comando: <code>bash p4/cf4/verificar-cf4.sh</code>.</figcaption></figure>

<figure class="shot"><img src="../cf4/capturas/03-recuperacion-y-transiciones.png" alt="Evidencia"><figcaption>Figura 6. C4 · Llamada de prueba fallida, recuperación y transiciones del circuito (13/13 comprobaciones). Comando: <code>bash p4/cf4/verificar-cf4.sh</code>.</figcaption></figure>
