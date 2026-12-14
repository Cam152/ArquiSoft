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
| CF3 | Todo corría en un solo equipo, y los votos, en una sola instancia de MongoDB: si caía, no se podía votar | **Cluster** | Clúster k3s de dos nodos (`k8s/`) y clúster MongoDB *Replica Set* de 3 nodos para los votos (`p4/cf3/docker-compose.cf3.yml`) |
| CF4 (definido por el equipo) | Si un servicio se colgaba, el gateway esperaba 5 s en cada petición antes de responder 502, y le seguía mandando tráfico | **Circuit Breaker + Retry** | `agr-gateway-or/src/resilience/breaker.ts` y `src/clients/upstream.ts` |

#### 4.3.1 Escenarios de confiabilidad

**CF1 · Replication**

| Parte | Descripción |
|---|---|
| **Fuente** | Una falla interna del sistema: el proceso de un componente se cuelga o termina, o se pierde su pod (por ejemplo, por una actualización o un desalojo). |
| **Estímulo** | El pod de `agr-gateway-or`, `agr-election-lo` o `agr-web-fr` deja de existir mientras los votantes usan el sistema. En `agr-audit-lo` y `agr-results-lo`, que tienen una sola réplica, cae su único pod. |
| **Artefacto** | Los Deployments de `k8s/apps/` y los Services que apuntan a ellos. |
| **Entorno** | Operación normal con carga de lecturas continua. |
| **Respuesta** | En los componentes con dos o más réplicas, las restantes siguen atendiendo mientras el Service retira el pod caído y el Deployment crea el reemplazo; `podAntiAffinity` intenta ubicarlo en otro nodo. En `agr-audit-lo` y `agr-results-lo` el Deployment crea otro pod; los eventos publicados mientras tanto esperan en sus colas durables y se procesan al volver el servicio. |
| **Medida de la respuesta** | Por componente: tasa de error durante la falla y segundos hasta recuperar las réplicas (`p4/cf1/verificar-cf1.sh`); para `agr-audit-lo`, eventos perdidos (debe ser 0) y cadena válida tras la recuperación. **Resultado** (k3d de 2 nodos, 2026-12-13, `p4/evidencias/integracion_k3d/03_cf1_replicacion.txt`): 26 comprobaciones OK y 0 fallas; las réplicas de los seis componentes replicados quedaron en nodos distintos; al eliminar un pod con carga de lecturas, 0 % de error en `agr-gateway-or` (331 peticiones, réplicas recuperadas en 7 s), `agr-election-lo` (335, 2 s) y `agr-web-fr` (347, 11 s). `agr-results-lo`, con una sola réplica, dio 3,2 % de error (8 de 250) y volvió en 11 s; `agr-audit-lo` volvió en 11 s con la cadena válida. Con eventos llegando, al borrar el pod de `agr-audit-lo` los 3 eventos de esa ventana quedaron encadenados (0 perdidos, prueba de S5 en 4.1.4). |

**CF2 · Service Discovery**

| Parte | Descripción |
|---|---|
| **Fuente** | El sistema de orquestación: una actualización, un reemplazo de pods o un cambio del número de réplicas. |
| **Estímulo** | Todos los pods se reemplazan (cambian sus IP) y el gateway pasa de 2 a 3 réplicas, sin cambiar ninguna configuración. |
| **Artefacto** | Los Services y sus nombres DNS (`agr-auth-lo:8081`, `agr-gateway-or:8080`, etc.), las URLs internas de los Deployments y CoreDNS. |
| **Entorno** | Operación normal. |
| **Respuesta** | Los clientes siguen llamando por nombre: CoreDNS sigue resolviendo y los endpoints del Service se actualizan al reemplazarse los pods. Login, elecciones y resultados siguen respondiendo de punta a punta, antes y después del cambio. |
| **Medida de la respuesta** | Nombres que resuelven (N de N, `nslookup` desde un pod); IP de endpoints antes y después (deben cambiar); ClusterIP del gateway antes y después (debe ser igual); login, `GET /elections`, `GET /results/1` y la salud de la web por nombre, antes y después del reemplazo y con el gateway en 3 réplicas (`p4/cf2/verificar-cf2.sh`). **Resultado** (k3d de 2 nodos, 2026-12-13, `p4/evidencias/integracion_k3d/04_cf2_service_discovery.txt`): 15 de 15 nombres completos resolvieron; tras reemplazar los pods de los 8 Deployments, las IP de sus endpoints cambiaron y la ClusterIP del gateway se conservó; las 4 comprobaciones de punta a punta pasaron después del reemplazo y con 3 réplicas del gateway, que luego volvió a 2. 62 comprobaciones OK y 0 fallas. |

**CF3 · Cluster: el nodo primario de la base de votos cae y el clúster sigue aceptando escrituras sin perder datos**

| Parte | Descripción |
|---|---|
| **Fuente** | Una falla de infraestructura: el nodo que tiene el rol `PRIMARY` de la base de votos se detiene de golpe (caída del proceso, del equipo o de la red). |
| **Estímulo** | `mongo-node1`, el `PRIMARY` del *Replica Set* `rs-agora`, deja de responder mientras se siguen escribiendo votos. |
| **Artefacto** | La capa de datos de los votos: el clúster MongoDB `rs-agora` de 3 nodos y la cadena de conexión multinodo de `agr-vote-lo`. Sobre él, el clúster k3s de dos nodos (`agora-control` y `agora-worker`) donde corre el resto de AGORA. |
| **Entorno** | Operación normal, con los 3 nodos sanos y la replicación activa, en una topología aparte con Docker Compose (`p4/cf3/docker-compose.cf3.yml`). |
| **Respuesta** | Los dos nodos que quedan dejan de recibir los *heartbeats* del `PRIMARY`, forman mayoría (2 de 3) y eligen uno nuevo sin intervención. Las escrituras siguen entrando por el nuevo `PRIMARY`. Cuando el nodo caído vuelve, copia del *oplog* lo que se escribió mientras estuvo fuera y se reincorpora como `SECONDARY`. |
| **Medida de la respuesta** | Nuevo `PRIMARY` elegido en 12 s o menos; escrituras aceptadas durante la caída; 0 escrituras confirmadas perdidas; el nodo que vuelve tiene todos los datos. **Resultado** (2026-12-13, 22:38, `p4/cf3/verificar-cf3.sh`): a los 12 s de detener `mongo-node1`, `mongo-node2` ya era `PRIMARY` y `mongo-node1` aparecía con `health: 0`; una escritura durante la caída fue confirmada (`acknowledged: true`); al volver, `mongo-node1` tenía los 2 documentos de la prueba (0 perdidos). |

**CF4 · Circuit Breaker + Retry: un servicio interno deja de responder y el gateway deja de esperarlo**

| Parte | Descripción |
|---|---|
| **Fuente** | Un servicio de lógica (por ejemplo `agr-election-lo`) que se cuelga, se reinicia o se cae. |
| **Estímulo** | El gateway sigue recibiendo peticiones que dependen de ese servicio. |
| **Artefacto** | `agr-gateway-or`, en sus llamadas a los seis servicios de lógica. |
| **Entorno** | Operación normal, con el resto de servicios sanos. |
| **Respuesta** | Tras 5 fallos seguidos hacia ese servicio, el gateway abre su circuito: deja de llamarlo y responde de inmediato 503 con `Retry-After`. A los 10 s deja pasar una sola llamada de prueba; si sale bien, el circuito se cierra y todo vuelve a la normalidad sin intervención. Las lecturas (GET) que fallan por un error pasajero se reintentan antes de darse por perdidas. Los circuitos de los demás servicios no cambian. |
| **Medida de la respuesta** | Con el circuito abierto, respuesta en milisegundos en lugar de los 5 s del tiempo máximo; 0 llamadas al servicio caído salvo la de prueba; recuperación sola a los 10 s o menos de volver el servicio; los demás circuitos siguen cerrados. **Resultado** (2026-12-10, Docker Compose, `p4/cf4/verificar-cf4.sh`, 13 de 13 comprobaciones): con `agr-election-lo` congelado, 5 peticiones de 4990 a 5145 ms (502) y luego 503 en 20 a 51 ms con `Retry-After: 10`, unas 100 a 250 veces más rápido; `/admin/circuits` registró 4 peticiones rechazadas sin llamar al servicio y los otros 5 circuitos siguieron cerrados; al volver el servicio, 200 en 33 a 48 ms. Son dos corridas (09:34 y 09:57). En k3d (2026-12-13, prueba de IO1): sin `agr-results-lo`, las primeras 5 respuestas tardaron de 0,36 a 3,5 s y las siguientes 12 a 15 ms con `Retry-After: 10`. |

#### 4.3.2 Tácticas arquitectónicas aplicadas

Se clasifican según las categorías de disponibilidad (detectar fallas, recuperarse de ellas y prevenirlas) y de
modificabilidad (retrasar el enlace) de Bass, Clements y Kazman.

| Escenario | Táctica | Categoría | Cómo se aplica en AGORA |
|---|---|---|---|
| CF1 | **Active Redundancy (Hot Spare)** | Recuperarse | Web, gateway, auth, voter y vote con 2 réplicas, y `agr-election-lo` con 3 (R1): todas atienden a la vez, así que si una cae las demás ya están sirviendo. |
| CF1 | **Spare (Cold Spare)** | Recuperarse | `agr-audit-lo`: el Deployment recrea el pod caído; un único escritor protege la cadena de S5. |
| CF1 | **Ping/Echo y Heartbeat** | Detectar | `readinessProbe` y `livenessProbe` consultan `/health` (o el puerto TCP) de cada pod cada 5–15 s. |
| CF1 | **Removal from Service** | Prevenir | Un pod que no pasa la readiness sale de los endpoints y no recibe tráfico; el `PodDisruptionBudget` impide drenajes voluntarios que dejen menos de una réplica. |
| CF1 | **Redundancia en nodos distintos** | Prevenir | `podAntiAffinity` reparte las réplicas entre nodos para que un nodo caído no se lleve a las dos. |
| CF1 | **Despliegue sin corte (actualización continua)** | Prevenir | `RollingUpdate` con `maxUnavailable: 0` actualiza sin bajar de las réplicas deseadas; `Recreate` en los componentes de un solo escritor o consumidor. |
| CF2 | **Defer Binding (en tiempo de ejecución)** | Modificabilidad | Los clientes enlazan con el nombre del Service en cada conexión, no con una IP fijada al desplegar. |
| CF2 | **Use an Intermediary** | Modificabilidad | El Service (ClusterIP) y CoreDNS desacoplan al cliente de los pods concretos. |
| CF3 | **Heartbeat** | Detectar | Los miembros de `rs-agora` se envían *heartbeats* cada 2 s; si el `PRIMARY` no responde en la ventana de elección (10 s por defecto), los demás lo marcan como caído (`health: 0`). En k3s, el kubelet de cada nodo reporta su estado al servidor. |
| CF3 | **Passive Redundancy (Warm Spare)** | Recuperarse | Los dos `SECONDARY` aplican el *oplog* del `PRIMARY` y tienen los mismos datos, pero no atienden escrituras hasta que uno es elegido `PRIMARY` por mayoría (2 de 3). |
| CF3 | **State Resynchronization** | Recuperarse | Al volver, el nodo caído copia del *oplog* las escrituras que se hicieron sin él y se reincorpora como `SECONDARY`, sin intervención manual. |
| CF3 | **Reconfiguration** | Recuperarse | En k3s, los pods de un nodo que no responde se vuelven a programar en el nodo que queda (tras el tiempo de desalojo, 300 s por defecto). |
| CF4 | **Exception Detection** | Detectar | Cada llamada del gateway termina en éxito (respuesta menor a 500) o en fallo (tiempo máximo, conexión rechazada o 5xx). Un 4xx cuenta como éxito, porque prueba que el servicio está vivo. |
| CF4 | **Retry** | Recuperarse | Solo los GET, ante 502, 503, 504 o conexión rechazada, hasta 2 veces con espera exponencial y algo de azar (de 100 a 150 ms y de 200 a 300 ms). Un tiempo máximo no se reintenta, porque solo multiplicaría la espera; las escrituras (voto, inicio de sesión) nunca se reintentan. |
| CF4 | **Degradation** | Recuperarse | Con el circuito abierto, lo que depende del servicio caído responde 503 de inmediato con `Retry-After`; el resto del sistema sigue igual, porque hay un circuito por servicio. |
| CF4 | **Ping/Echo (llamada de prueba)** | Detectar | En semiabierto, una sola llamada real decide si el servicio volvió; si falla, el circuito se vuelve a abrir otros 10 s. |

#### 4.3.3 Patrones arquitectónicos aplicados

**CF1 · Replication (Hot Spare y Cold Spare)**

- **Implementación.** Un archivo por componente en `k8s/apps/` (Deployment, Service y `PodDisruptionBudget` para los
  replicados), todos con `kustomization.yaml` y enlazados desde `k8s/kustomization.yaml`.

| Componente | Réplicas | Tipo | Estrategia | Probes |
|---|:-:|---|---|---|
| `agr-web-fr` | 2 | Hot Spare | RollingUpdate | readiness y liveness HTTP |
| `agr-gateway-or` | 2 | Hot Spare | RollingUpdate | readiness y liveness HTTP |
| `agr-auth-lo`, `agr-voter-lo` | 2 | Hot Spare | RollingUpdate | startup, readiness y liveness HTTP |
| `agr-election-lo` | 3 | Hot Spare | RollingUpdate | readiness HTTP (consulta la BD); liveness TCP |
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
  de memoria en cada contenedor; `UVICORN_WORKERS=2` y un pool de 5 + 5 conexiones por worker en `agr-election-lo` (la imagen usa 4 workers y
  20 conexiones cada uno): con 3 réplicas son como máximo 60 conexiones, bajo el límite de 100 de PostgreSQL. Las imágenes son las de GHCR
  (`ghcr.io/cam152/arquisoft/<componente>`), publicadas por el job `publish` de `.github/workflows/ci.yml`.
- **Ubicación.** `podAntiAffinity` preferida (`kubernetes.io/hostname`): reparte las réplicas entre nodos y no impide
  programarlas juntas cuando queda un solo nodo.
- **Verificación.** `p4/cf1/verificar-cf1.sh` (réplicas, reparto entre nodos, eliminación de pods bajo carga y
  recuperación). Salidas en `p4/evidencias/integracion_k3d/03_cf1_replicacion.txt` (2026-12-13) y [`p4/cf1/`](../cf1/README.md).
- **Riesgos que quedan.** (a) `agr-results-lo`, `agr-audit-lo`, las bases y el broker siguen siendo puntos únicos de
  falla: mientras se recrean, sus funciones no están disponibles (los eventos esperan en el broker). (b) Con la afinidad
  preferida, tras perder un nodo las dos réplicas pueden quedar juntas en el que sobrevive. (c) La primera vez que
  arranca `agr-auth-lo` con dos réplicas a la vez, el sembrado de votantes puede ejecutarse dos veces; una réplica falla
  y se reinicia, y el estado final es correcto. (d) `kube-proxy` balancea por conexión: una conexión persistente del
  gateway a un servicio se queda en una réplica.

**CF2 · Service Discovery**

- **Implementación.** Un Service `ClusterIP` por componente (`k8s/apps/`) y Services *headless* para las bases
  (`k8s/data/`), con el selector `app=<componente>` y el puerto con nombre `http`. Las URLs internas son nombres de
  Service: `AUTH_SERVICE_URL=http://agr-auth-lo:8081` y equivalentes en el gateway, `GATEWAY_INTERNAL_URL` en la web y
  `agr-<x>-db` / `agr-broker-as` en las cadenas de conexión. Son los mismos valores de `docker-compose.yml`, así que el
  código no cambió y el sistema sigue corriendo con Docker Compose.
- **Verificación.** `p4/cf2/verificar-cf2.sh` (Services y endpoints, `nslookup` desde un pod, prueba de punta a punta,
  reemplazo de todos los pods con comparación de IP, y escalado del gateway). Salidas en `p4/evidencias/integracion_k3d/04_cf2_service_discovery.txt` (2026-12-13) y [`p4/cf2/`](../cf2/README.md).
- **Riesgos que quedan.** Los nombres cortos solo funcionan dentro del namespace `agora`. Un cliente que cachea el DNS por mucho tiempo vería la
  IP vieja; en AGORA los clientes llaman a la ClusterIP del Service, que no cambia, y solo los Services *headless* de
  las bases devuelven IP de pods.

<!-- FIN sección Miguel: 4.3 -->

**CF3 · Cluster**

El patrón Cluster agrupa varias máquinas que trabajan como un solo sistema, de modo que la caída de una no detiene el
servicio. En AGORA se aplica en dos niveles:

- **Clúster de cómputo (k3s).** Dos equipos administrados por k3s como un solo sistema: `agora-control` (servidor k3s,
  bases, broker y caché, con la etiqueta `agora-data=true`) y `agora-worker` (agente). Las réplicas sin estado se
  reparten entre los dos con `podAntiAffinity` (CF1) y se encuentran por nombre sin importar el nodo (CF2). Los
  manifiestos están en `k8s/`; las bases y el broker son StatefulSets con su volumen (`local-path`) fijos en
  `agora-control` por `nodeSelector`.
- **Clúster de datos para los votos (MongoDB *Replica Set*).** `p4/cf3/docker-compose.cf3.yml` levanta `rs-agora` con 3
  nodos de MongoDB 7 (`mongo-node1` con prioridad 2 y `mongo-node2` y `mongo-node3` con prioridad 1), un contenedor
  que lo inicializa (`rs.initiate`) y `agr-vote-lo` conectado con la cadena multinodo
  `mongodb://mongo-node1,mongo-node2,mongo-node3/?replicaSet=rs-agora&w=majority&readPreference=primaryPreferred`:
  el driver descubre solo cuál nodo es `PRIMARY` y una escritura se confirma cuando la tiene la mayoría. Con 3 nodos, la
  mayoría es 2, así que una partición no puede dejar dos `PRIMARY` a la vez (*split-brain*). Cada nodo se limita a 350 MB
  y `--oplogSize 64` para que la topología corra en un equipo de pruebas.

**Verificación.** La base del clúster k3s se comprobó con las capturas de las Figuras 1, 2 y 3: los dos nodos en `Ready`,
los StatefulSets con sus PVC en `Bound` y un pod de `agora-worker` que llega a `agr-auth-db`, en el otro nodo, por el
nombre de su Service. Las pruebas de 4.1.4 (matriz de S3) y de 4.2.4 (rendimiento) corrieron con las réplicas
repartidas entre los dos nodos. La conmutación por falla del *Replica Set* se comprobó con `p4/cf3/verificar-cf3.sh`
(Figuras 4, 5 y 6; salida completa en `p4/cf3/evidencia_cf3.txt`).

<figure class="shot"><img src="../cf3/capturas/capturas01-cluster-nodos.png" alt="Evidencia"><figcaption>Figura 1. CF3 · Los dos nodos del clúster en estado Ready. Comando: <code>kubectl get nodes -o wide</code>.</figcaption></figure>

<figure class="shot"><img src="../cf3/capturas/capturas02-statefulsets-pvc.png" alt="Evidencia"><figcaption>Figura 2. CF3 · StatefulSets del namespace agora y sus PVC vinculados (Bound). Comandos: <code>kubectl get statefulsets -n agora</code> y <code>kubectl get pvc -n agora</code>.</figcaption></figure>

<figure class="shot"><img src="../cf3/capturas/capturas03-comunicacion-nodos.png" alt="Evidencia"><figcaption>Figura 3. CF3 · Un pod en agora-worker llega a agr-auth-db, en el otro nodo, por el nombre de su Service. Comando: <code>kubectl exec -n agora netcheck-worker -- nc -zv -w 5 agr-auth-db 5432</code>.</figcaption></figure>

<figure class="shot"><img src="../cf3/capturas/01-cluster-activo-y-replicacion.png" alt="Evidencia"><figcaption>Figura 4. CF3 · Pasos 1 a 3 de <code>p4/cf3/verificar-cf3.sh</code>: <code>rs-agora</code> con 1 PRIMARY y 2 SECONDARY, un documento escrito en el PRIMARY y leído en un SECONDARY.</figcaption></figure>

<figure class="shot"><img src="../cf3/capturas/02-caida-primary-y-failover.png" alt="Evidencia"><figcaption>Figura 5. CF3 · Pasos 4 y 5: se detiene <code>agr-mongo-node1</code> y, 12 s después, <code>mongo-node2</code> es PRIMARY y <code>mongo-node1</code> aparece con <code>health: 0</code>.</figcaption></figure>

<figure class="shot"><img src="../cf3/capturas/03-escritura-durante-fallo-y-recuperacion.png" alt="Evidencia"><figcaption>Figura 6. CF3 · Pasos 6 a 8: escritura confirmada durante la caída y, al volver, <code>mongo-node1</code> tiene los dos documentos.</figcaption></figure>

| Medida | Esperado | Obtenido | ¿Cumple? |
|---|---|---|:-:|
| Nodos del clúster k3s | 2 en `Ready` | `agora-control` y `agora-worker` en `Ready` | Sí |
| Comunicación entre pods de nodos distintos | abierta, por nombre | `agora-worker` → `agr-auth-db:5432` abierta | Sí |
| Nuevo `PRIMARY` tras detener el actual | ≤ 12 s | `mongo-node2` ya era `PRIMARY` a los 12 s | Sí |
| Escritura durante la caída | confirmada | `acknowledged: true` | Sí |
| Datos en el nodo que vuelve | todos (0 perdidos) | 2 de 2 documentos | Sí |

- **Riesgos que quedan.**
  - **Si cae `agora-control`, el clúster no se recupera solo.** En ese nodo están el servidor de k3s y todas las bases y
    el broker (`nodeSelector`); con un solo servidor no hay plano de control de respaldo. El patrón protege de la caída
    de `agora-worker`, no de la de `agora-control`.
  - **El *Replica Set* corre en su propia topología** (`p4/cf3/docker-compose.cf3.yml`). En el despliegue de `k8s/`,
    `agr-votes-db` es un StatefulSet de una réplica; el siguiente paso es llevar `rs-agora` al clúster como un
    StatefulSet de 3 réplicas repartidas entre nodos.

**CF4 · Circuit Breaker + Retry**

El Circuit Breaker envuelve las llamadas a un servicio remoto y cuenta sus fallos. Mientras está **cerrado**, las
llamadas pasan. Tras varios fallos seguidos se **abre**: las llamadas fallan de inmediato, sin llegar al servicio.
Pasado un tiempo queda **semiabierto** y deja pasar una sola llamada de prueba, que decide si vuelve a cerrarse o a
abrirse. Se combina con **Retry**, que repite una llamada fallida cuando el error es pasajero.

```
               5 fallos seguidos                 pasan 10 s
  CERRADO ─────────────────────────▶ ABIERTO ────────────────▶ SEMIABIERTO
     ▲                                  ▲                          │
     │                                  └── la prueba falla ───────┤
     └──────────────── la llamada de prueba sale bien ─────────────┘
```

- **Implementación.**
  - `agr-gateway-or/src/resilience/breaker.ts`: la máquina de estados (`closed`, `open` y `half_open`) y un circuito por
    servicio.
  - `src/clients/upstream.ts`: toda llamada del gateway pasa por `callUpstream`, que consulta el circuito, aplica los
    reintentos, registra un solo resultado por llamada lógica y, con el circuito abierto, responde 503 con `Retry-After`.
    La usan los clientes de los seis servicios (`src/clients/*.ts`) y el reenvío de `src/routes/forward.ts`.
  - `GET /admin/circuits`, con la llave de administración, muestra el estado de cada circuito, y cada cambio de estado
    queda en el log como `{"circuit", "from", "to", "reason"}`.
  - Configuración por variables de entorno, con los mismos valores en `docker-compose.yml` y en
    `k8s/apps/agr-gateway-or.yaml`: `CB_FAILURE_THRESHOLD=5`, `CB_RESET_TIMEOUT_MS=10000`, `RETRY_MAX=2` y
    `RETRY_BASE_MS=100`.
- **Decisiones.**
  - **Un circuito por servicio.** La caída de un servicio no afecta las llamadas a los demás; es un aislamiento en la
    línea del patrón *Bulkhead*.
  - **Saga del voto.** Si el circuito de `agr-vote-lo` está abierto, el voto no sale del gateway: se desmarca la
    participación y el votante recibe 503 con "Tu voto no quedó registrado; intenta de nuevo en unos segundos". La
    compensación (`unmarkVoted`) no pasa por el circuito, para que el votante nunca quede marcado sin voto.
  - **Solo se reintentan lecturas.** Un voto o un inicio de sesión repetidos podrían tener efectos dobles; un tiempo
    máximo no se reintenta porque el usuario ya esperó todo ese tiempo.
  - **El stream SSE de resultados no usa el circuito**, porque es una conexión larga y el navegador ya la reconecta.
- **Verificación.** 12 pruebas automáticas en `agr-gateway-or/test/resilience.test.ts`: el circuito con un reloj
  simulado y el gateway contra servicios simulados que fallan, se cuelgan o vuelven. Corren en CI con las 35 anteriores
  (47 de 47) y con `npm run typecheck`. La prueba de punta a punta es `p4/cf4/verificar-cf4.sh`: congela
  `agr-election-lo` con `docker compose pause` y mide `GET /api/elections` por el proxy en cada fase (Figuras 7, 8 y 9;
  salida completa en `p4/cf4/evidencia_cf4.txt`).

<figure class="shot"><img src="../cf4/capturas/01c-pruebas-cf4.png" alt="Evidencia"><figcaption>Figura 7. CF4 · Las 12 pruebas del circuit breaker dentro de <code>npm test</code> de agr-gateway-or (47/47). Comando: <code>npm test</code> en <code>agr-gateway-or</code>.</figcaption></figure>

<figure class="shot"><img src="../cf4/capturas/02-servicio-congelado-y-circuito-abierto.png" alt="Evidencia"><figcaption>Figura 8. CF4 · Con agr-election-lo congelado, 5 peticiones tardan ≈ 5 s y después el gateway responde 503 en 20–35 ms con el circuito abierto; solo el circuito del Election Service está abierto. Comando: <code>bash p4/cf4/verificar-cf4.sh</code>.</figcaption></figure>

<figure class="shot"><img src="../cf4/capturas/03-recuperacion-y-transiciones.png" alt="Evidencia"><figcaption>Figura 9. CF4 · Llamada de prueba fallida, recuperación y transiciones del circuito (13/13 comprobaciones). Comando: <code>bash p4/cf4/verificar-cf4.sh</code>.</figcaption></figure>

| Fase (`verificar-cf4.sh`, 2026-12-10) | Esperado | Obtenido | ¿Cumple? |
|---|---|---|:-:|
| Sistema normal | 200 | 200 en 47 a 177 ms | Sí |
| Servicio congelado, circuito cerrado (5 peticiones) | 502 tras el tiempo máximo | 502 en 4975 a 5145 ms | Sí |
| Circuito abierto | 503 inmediato con `Retry-After` | 503 en 20 a 51 ms, `Retry-After: 10` | Sí |
| Llamadas al servicio con el circuito abierto | 0, salvo la de prueba | `/admin/circuits`: rechazadas sin llamarlo | Sí |
| Llamada de prueba con el servicio aún caído | el circuito se vuelve a abrir | 502 en 5011 a 5062 ms y luego 503 en 23 a 26 ms | Sí |
| Recuperación al volver el servicio | ≤ 10 s, sin intervención | 200 en la llamada de prueba (33 a 48 ms) y el circuito se cierra | Sí |
| Aislamiento | los demás circuitos cerrados | los otros 5 en `closed` durante toda la prueba | Sí |
| En k3d, sin `agr-results-lo` (prueba de IO1, 2026-12-13) | 503 rápido con `Retry-After` | 5 respuestas de 0,36 a 3,5 s y luego 12 a 15 ms con `Retry-After: 10`; 200 a los 10 s de volver | Sí |

Los tiempos son de las dos corridas de `verificar-cf4.sh` del 2026-12-10 (09:34 y 09:57); las Figuras 8 y 9 son de
la segunda. La fila de k3d sale de `p4/evidencias/integracion_k3d/05_io1_interoperabilidad.txt`.

- **Riesgos que quedan.**
  - **Cada réplica del gateway tiene sus propios circuitos.** Con 2 réplicas, cada una necesita sus propios 5 fallos
    para abrir el suyo, así que el servicio caído recibe hasta el doble de llamadas antes de quedar aislado.
  - **El umbral cuenta fallos seguidos, no una tasa.** Un servicio que falla una de cada dos llamadas nunca abre el
    circuito.
  - **Los 5 primeros usuarios siguen esperando el tiempo máximo** (5 s) antes de que el circuito se abra.
  - **Sin métricas.** El estado solo se ve en `/admin/circuits` y en el log; no hay alertas.
