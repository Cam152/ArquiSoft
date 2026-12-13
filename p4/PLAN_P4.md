# Plan de trabajo · Prototipo 4 · Equipo 1b

**AGORA, sistema de votación electrónica.** Arquitectura de Software, UNAL, 2026-II.

| | |
|---|---|
| Entrega | **Lunes 14 de diciembre**: `p4_1b.md` exportado a `p4_1b.pdf`, por MiCampus (una sola persona) |
| Presentación | Martes 15 de diciembre, en clase |
| Días de trabajo | Jueves 10, viernes 11, sábado 12 y domingo 13 |
| Rama de integración | `p4` |

## Contenido

1. Qué pide el P4 y cómo lo vamos a cumplir
2. Cómo está dividido el trabajo
3. Reparto por integrante
4. El artefacto `p4_1b` (roles, índice, plantillas, revisión)
5. Cronograma por horas
6. Pruebas de rendimiento
7. Forma de trabajo con GitHub
8. Riesgos y plan B

---

## 1. Qué pide el P4 y cómo lo vamos a cumplir

AGORA pasa de Docker Compose a un **clúster k3s de 2 o 3 equipos físicos**, igual que en el Lab 8. Esa sola decisión
cubre el patrón Clúster y, casi sin trabajo extra, el Service Discovery y el Hot Spare. El resto del esfuerzo va a la
caché, el circuit breaker, la interoperabilidad, las pruebas de rendimiento y volver a verificar la seguridad.

| Requisito | Patrón | Implementación en AGORA |
|---|---|---|
| Rendimiento 1 | **Load Balancer** (obligatorio) | `agr-proxy-rp` reparte con `least_conn` entre las réplicas de `agr-gateway-or`. El Service de k8s reparte entre las réplicas de `agr-election-lo` |
| Rendimiento 2 | **Cache-Aside** (lo define el equipo) | Redis `agr-cache-db` delante de PostgreSQL en `agr-election-lo`. Ataca el cuello de botella que encontró el R4 del P3 |
| Confiabilidad 1 | **Replicación: Hot Spare** (obligatorio) | Todos los servicios sin estado con 2 o más réplicas activas, repartidas entre nodos (`podAntiAffinity`) y con `PodDisruptionBudget` |
| Confiabilidad 2 | **Service Discovery** (obligatorio) | Services y CoreDNS: cada servicio encuentra a los demás por nombre (`agr-voter-lo.agora.svc.cluster.local`), nunca por IP |
| Confiabilidad 3 | **Cluster** (obligatorio) | k3s con varios nodos. Se apaga un nodo con carga encima y el sistema sigue votando |
| Confiabilidad 4 | **Circuit Breaker** (lo define el equipo) | En `agr-gateway-or`, sobre las llamadas a los servicios de lógica, con timeout y reintento solo en las lecturas |
| Interoperabilidad | **Orquestación y coreografía entre microservicios** | Un voto cruza seis lenguajes (TypeScript, Java, Python, Go, Rust y C#) y dos protocolos. **Orquestación:** la saga del voto en `agr-gateway-or` coordina por HTTP/JSON a auth, election, voter y vote, y compensa si algo falla. **Coreografía:** `agr-vote-lo` publica `VoteRegistered` en RabbitMQ (fanout), y `agr-results-lo` y `agr-audit-lo` reaccionan cada uno por su cuenta, sin coordinador |
| Seguridad | S1 a S5 del P3 | Se vuelven a probar en k8s. S3 pasa de redes de Docker a **NetworkPolicies** |

## 2. Cómo está dividido el trabajo

No se asigna un patrón por persona, porque cada patrón atraviesa varios componentes y capas. Cada integrante tiene
**tres responsabilidades que se cruzan**:

1. **Sus componentes.** Cada quien migra a k8s los componentes que ya tiene a cargo (README §13), con la plantilla común.
   Así nadie depende de que otro le despliegue lo suyo.
2. **Un frente técnico transversal.** Una pieza que toca a varios componentes y que el integrante lidera.
3. **Sus secciones del documento**, y la revisión de las de otro integrante.

La división busca **equilibrar la carga en el tiempo**. Esteban carga más el jueves y el viernes, porque monta el clúster, y
el domingo hace el armado final. Maicol carga más el sábado, con las pruebas. Los demás trabajan sobre todo el viernes
y el sábado por la mañana.

### Matriz patrón × integrante

**L** = lidera, **C** = colabora. Cada patrón tiene al menos dos personas.

| Patrón | Esteban | Cristian | David | Camilo | Miguel | Maicol |
|---|:-:|:-:|:-:|:-:|:-:|:-:|
| Load Balancer | C | **L** | C | | | C |
| Cache-Aside | | | **L** | | | C |
| Hot Spare | C | | | **L** | | C |
| Service Discovery | C | | **L** | | C | |
| Cluster | **L** | | | C | | C |
| Circuit Breaker | | | C | **L** | | |
| Orquestación y coreografía | | C | C | C | **L** | C |
| Seguridad S1 a S5 | C (S4) | **L** (S2) | C (S3) | C (S5) | C (S1) | |

## 3. Reparto por integrante

### Esteban Prieto Lugo · Plataforma y clúster

**Componentes:** `agr-auth-lo`, `agr-auth-db`.

| Tarea técnica | Entregable | Plazo |
|---|---|---|
| Montar k3s: un *server* y uno o dos *agents*, namespace `agora`, nodos etiquetados | `k8s/README.md` con los comandos para unir un nodo | Jue 14:00 |
| Registry local (`registry:2` en el nodo server, con `registries.yaml` en cada nodo) para que cualquier pod corra en cualquier nodo | `k8s/registry/` y `scripts/push-images.sh` | Jue 18:00 |
| **Plantilla de manifiestos:** Deployment con readiness y liveness probes, `requests` y `limits`, `podAntiAffinity` preferida; Service ClusterIP; StatefulSet con PVC para las bases | `k8s/_template/` | **Jue 14:00 (bloquea a todos)** |
| Secrets y ConfigMaps comunes. Al repo solo va `secrets.example.yaml` | `k8s/base/` | Jue 20:00 |
| `k8s/deploy.sh`: aplica todo en orden (bases → broker → lógica → gateway → borde) | script | Vie 12:00 |
| **Prueba del patrón Cluster:** apagar un nodo con k6 corriendo y armar la línea de tiempo de eventos | E-C1 a E-C3 | Sáb 18:00 |
| **Editor del artefacto** (§4.1): revisar los PR de `p4/secciones/`, unir, generar el PDF y subirlo | `artifacts/p4_1b.pdf` | Dom 22:00 |

### Cristian Felipe Moreno Gómez · Borde, balanceo y seguridad

**Componentes:** `agr-proxy-rp`, `agr-web-fr`.

| Tarea técnica | Entregable | Plazo |
|---|---|---|
| `agr-proxy-rp` en k8s con 2 réplicas, expuesto por NodePort 30443 → 443; el certificado como Secret `tls` | `k8s/agr-proxy-rp/` | Vie 12:00 |
| **Load Balancer:** `upstream` hacia un Service *headless* del gateway con `resolve`, para que Nginx vea cada pod y reparta con `least_conn`. El log con `$upstream_addr` sirve de evidencia | `nginx.conf` y E-LB1 | Vie 18:00 |
| **NetworkPolicies de S3**, junto con David: `default-deny` y una regla por cada red del `docker-compose.yml` del P3 | `k8s/netpol/` | Sáb 11:00 |
| Volver a probar S1 (TLS y HSTS), S2 (solo el proxy queda expuesto) y S4 (límite por IP y bloqueo de cuenta) | E-S1 a E-S5 | Sáb 18:00 |
| Riesgo a documentar en S4: con 2 réplicas del proxy, `limit_req` cuenta por réplica. El bloqueo de cuenta no cambia, porque vive en `agr-auth-db` | texto de S4 | Dom 12:00 |

### David Fernando Benjumea Mora · Caché y Service Discovery

**Componentes:** `agr-gateway-or`, `agr-election-lo`, `agr-elections-db`, y el nuevo `agr-cache-db` (Redis).

| Tarea técnica | Entregable | Plazo |
|---|---|---|
| **Service Discovery:** todas las URLs del gateway apuntan a nombres de Service; quitar cualquier IP fija; readiness del gateway | manifiestos y E-SD1 (`nslookup`, `kubectl get endpoints` antes y después de escalar) | Vie 14:00 |
| **Cache-Aside** en `agr-election-lo`: leer de Redis y, si no está, ir a PostgreSQL y guardarlo con un TTL corto (5 s) | código y `agr-cache-db` | Vie 20:00 |
| Invalidar la caché al crear, editar, abrir o cerrar una elección | código y prueba | Vie 20:00 |
| Variable `CACHE_ENABLED` para encender o apagar la caché sin reconstruir la imagen, y encabezado `X-Cache: HIT` o `MISS` como evidencia | código | Vie 20:00 |
| `agr-election-lo` con 3 réplicas y sin estado en memoria | manifiesto | Vie 20:00 |
| Revisar las NetworkPolicies de S3 con Cristian (S3 es su escenario del P3) | revisión del PR | Sáb 11:00 |

### Camilo Borja Rojas · Circuit Breaker y Hot Spare

**Componentes:** `agr-voter-lo`, `agr-voters-db`, `agr-audit-lo`, `agr-audit-db`.

| Tarea técnica | Entregable | Plazo |
|---|---|---|
| **Circuit Breaker** en el gateway con `opossum`, en `agr-gateway-or/src/resilience/` y coordinado con David: timeout de 2 s, se abre con 50 % de errores y se vuelve a probar a los 10 s, un circuito por servicio | código y pruebas unitarias | Vie 20:00 |
| Respuesta con el circuito abierto: en el voto, **503 con `Retry-After`** (nunca un éxito falso); en los resultados, el último valor en caché | código | Vie 20:00 |
| Reintento con espera exponencial **solo en los GET** (el voto no es idempotente) | código | Vie 20:00 |
| **Hot Spare:** revisar que todo servicio sin estado tenga 2 o más réplicas, anti-affinity y `PodDisruptionBudget` con `minAvailable: 1` | `k8s/pdb/` | Sáb 11:00 |
| Evidencias: borrar pods con carga (Hot Spare); apagar `agr-voter-lo` y ver el circuito abrirse y cerrarse (Circuit Breaker) | E-HS1, E-HS2, E-CB1 a E-CB3 | Sáb 18:00 |

### Miguel Angel Zamudio Villa · Interoperabilidad (orquestación y coreografía) y vistas

**Componentes:** `agr-results-lo`, `agr-results-db`.

| Tarea técnica | Entregable | Plazo |
|---|---|---|
| **Contratos:** OpenAPI de los endpoints internos que usa la saga, y AsyncAPI del evento `VoteRegistered` con un campo `schema_version` | `p4/interop/openapi.yaml` y `asyncapi.yaml` | Jue 22:00 |
| **ID de correlación:** el proxy crea `X-Request-ID` (`$request_id`, con Cristian); el gateway lo pasa a cada llamada de la saga (con David), y `agr-vote-lo` lo pone en el `correlation_id` del mensaje AMQP (con Maicol) | PR a proxy, gateway y vote | Vie 18:00 |
| Cada servicio escribe el ID en sus logs: `agr-results-lo` (propio) y `agr-audit-lo` (con Camilo) | código | Vie 20:00 |
| **Evidencia de orquestación:** traza de un voto a través de los seis servicios (`kubectl logs` filtrado por el ID) y una compensación forzada (voter marca, vote falla y se desmarca) | E-IO1, E-IO2 | Sáb 14:00 |
| **Evidencia de coreografía:** el evento llega a results y a audit. Con `agr-audit-lo` en 0 réplicas, el voto se acepta igual, el mensaje espera en la cola quorum y se procesa al volver | E-IO3, E-IO4 | Sáb 18:00 |
| Prueba de contrato: un evento sin un campo obligatorio va a la cola de cartas muertas y no tumba a los consumidores | E-IO5 | Sáb 18:00 |
| Vistas C&C y de descomposición del P4 (marcando qué conectores son orquestados y cuáles coreografiados) | `p4/diagramas/` | Dom 12:00 |

### Maicol Sebastián Olarte Ramírez · Pruebas de rendimiento

**Componentes:** `agr-vote-lo`, `agr-votes-db`, `agr-broker-as`, `agr-admin-fr`.

| Tarea técnica | Entregable | Plazo |
|---|---|---|
| MongoDB y RabbitMQ como StatefulSet; la CLI `agora` apunta al proxy | manifiestos | Vie 12:00 |
| Pasar `p3/perf` a `p4/perf`: URLs del clúster, sembrar votantes de carga, `run.sh` que guarda la configuración junto a cada resultado | `p4/perf/` | Jue 22:00 |
| Script de carga constante `r5-steady.js` para las pruebas de confiabilidad de Esteban y Camilo | script | Vie 14:00 |
| **Línea base** en k3s (1 réplica, sin caché) | resultados | Vie 22:00 |
| **Rendimiento 1 y 2** (ver §6) y gráficas con `make_charts.py` | `p4/perf/results/` y `charts/` | Sáb 20:00 |
| **Esqueleto del artefacto** (`p4/secciones/` con títulos y plantillas) y `artifacts/build_p4.py` | archivos y script | Jue 20:00 |
| Análisis de resultados (4.2.4) | texto | Dom 12:00 |

## 4. El artefacto `p4_1b`

El artefacto es lo que se califica y lo único que el profesor lee antes de la presentación. Por eso tiene **un
editor, un índice fijo desde el jueves, plantillas y una revisión cruzada**, y no se escribe todo el domingo.

### 4.1 Roles

| Rol | Quién | Qué hace |
|---|---|---|
| **Editor** | Esteban | Dueño del índice y del estilo. Revisa cada PR de `p4/secciones/`, une el documento, genera el PDF y lo sube |
| **Esqueleto y script del PDF** | Maicol (jueves) | Crea los archivos de `p4/secciones/` con los títulos y la plantilla, y `artifacts/build_p4.py`, que los une en orden, genera `p4_1b.md` y lo exporta a PDF (a partir de `lab8/build_pdf.py`) |
| **Estilo de los diagramas** | Miguel | `p4/gen_diagramas.py`, a partir del de `lab8`: mismas formas, colores y leyenda en las cuatro vistas. Cada autor de una vista la dibuja con ese generador |
| **Autor** | Uno por sección (§4.2) | Escribe su sección **el mismo día en que termina la tarea técnica**, no el domingo |
| **Revisor** | Uno por sección, distinto del autor | Revisa el contenido y la plantilla con la lista del §4.5 y aprueba el PR |

### 4.2 Índice del artefacto y autores

El índice sigue **exactamente el orden del enunciado (§3.1)** y la numeración del `p3_1b.md`. Cada fila es un archivo
en `p4/secciones/`; `build_p4.py` los une en este orden.

| Archivo | Sección del artefacto | Autor | Revisor |
|---|---|---|---|
| `00_portada.md` | Portada: Prototipo 4, equipo 1b, curso, fecha | Esteban | Maicol |
| `01_equipo.md` | **1. Equipo:** nombre (1b) y nombres completos | Esteban | Maicol |
| `02_sistema.md` | **2. Sistema de software:** 2.1 nombre, 2.2 logo, 2.3 descripción (qué cambia en el P4) | Maicol | Esteban |
| `03_1_cc.md` | **3.1 Estructura C&C:** 3.1.1 vista · 3.1.2 elementos y relaciones · 3.1.3 estilos y patrones | Miguel | David |
| `03_2_despliegue.md` | **3.2 Estructura de despliegue:** 3.2.1 vista (nodos, pods, Services) · 3.2.2 elementos y relaciones · 3.2.3 patrones | Esteban | Cristian |
| `03_3_capas.md` | **3.3 Estructura por capas:** 3.3.1 vista · 3.3.2 elementos y relaciones · 3.3.3 patrones | Camilo | Miguel |
| `03_4_descomposicion.md` | **3.4 Estructura de descomposición:** 3.4.1 vista · 3.4.2 elementos y relaciones | Miguel | Camilo |
| `04_1_seguridad.md` | **4.1 Seguridad:** 4.1.1 escenarios S1 a S5 · 4.1.2 tácticas · 4.1.3 patrones · 4.1.4 reverificación en k8s | Cristian | David |
| `04_2_rendimiento.md` | **4.2 Rendimiento y escalabilidad:** 4.2.1 escenarios (R1 Load Balancer: Cristian; R2 Cache-Aside: David) · 4.2.2 tácticas · 4.2.3 patrones · 4.2.4 análisis y resultados de las pruebas (Maicol) | Maicol (une) | David |
| `04_3_confiabilidad.md` | **4.3 Confiabilidad:** 4.3.1 escenarios (C1 Hot Spare y C4 Circuit Breaker: Camilo; C2 Service Discovery: David; C3 Cluster: Esteban) · 4.3.2 tácticas · 4.3.3 patrones | Camilo (une) | Esteban |
| `04_4_interoperabilidad.md` | **4.4 Interoperabilidad:** 4.4.1 escenario · 4.4.2 tácticas (*Orchestrate*, *Tailor Interface*) · 4.4.3 patrones (orquestación y coreografía) | Miguel | David |
| `05_conclusiones.md` | **5. Conclusiones** (media página: qué ganó la arquitectura y qué límites quedan) | Esteban | Todos |

En las secciones que tienen varios autores, cada uno escribe sus escenarios y quien "une" ordena las tácticas y los
patrones para que no se repitan.

### 4.3 Plantillas

**Cada escenario de calidad** lleva estas partes, en este orden:

1. Título: `C2 · Service Discovery: un servicio se mueve de nodo y nadie pierde la conexión`.
2. Tabla de Bass con seis filas: **Fuente, Estímulo, Artefacto, Entorno, Respuesta, Medida de respuesta**. La medida
   tiene que ser un número verificable (p. ej. "0 votos fallidos, recuperación en menos de 10 s").
3. Tácticas aplicadas, con su nombre en el catálogo de Bass.
4. Patrón: qué es en una frase, y **dónde está en AGORA** (componente, archivo y configuración).
5. Evidencia: figura numerada con el comando que la produjo.
6. Resultado medido contra la medida de respuesta: cumple o no cumple, y por qué.

**Cada estructura** lleva: la vista como figura (en página horizontal si es grande), una tabla de **elementos** (nombre,
tipo, tecnología, responsabilidad), una tabla de **relaciones** o conectores (origen, destino, protocolo, sincronía) y
los estilos o patrones con el elemento donde se ven.

### 4.4 Convenciones

- **Nombres:** siempre `agr-<nombre>-<nivel>`, iguales en el texto, los diagramas y los manifiestos.
- **Identificadores:** escenarios `S1`–`S5`, `R1`–`R2`, `C1`–`C4` e `I1`; los mismos en el documento, las evidencias y la
  presentación.
- **Figuras:** `Figura n. <descripción>` con numeración continua; archivos en `p4/evidencias/E-<id>_<tema>.png` (p. ej.
  `E-C3_nodo_apagado.png`). Las capturas de terminal deben leerse: zoom grande y fondo claro.
- **Gráficas de rendimiento:** las genera `make_charts.py`, con los mismos colores y ejes rotulados con unidades.
- **Redacción:** español, impersonal, oraciones cortas; nada de "como se ve arriba" sin número de figura.
- **Lo que cambió del P3:** cada vista y la seguridad llevan un párrafo corto "Cambios frente al P3".

### 4.5 Lista de revisión

**Cada sección, antes de aprobar el PR:**

- ☐ Sigue la plantilla del §4.3 y los títulos del índice del §4.2.
- ☐ Cada escenario tiene una medida de respuesta numérica y un resultado medido.
- ☐ Cada figura tiene número, pie y se lee en el PDF.
- ☐ Los nombres coinciden con los manifiestos de `k8s/`.

**Todo el documento, el domingo a las 20:00** (el editor, con el enunciado al lado):

- ☐ Están todos los puntos del §3.1 del enunciado, en el mismo orden.
- ☐ Hay 2 escenarios de rendimiento, 4 de confiabilidad, 1 de interoperabilidad y los 5 de seguridad.
- ☐ Están el Load Balancer, el Hot Spare, el Service Discovery y el Cluster, cada uno nombrado como en el enunciado.
- ☐ Están las pruebas de rendimiento con su análisis.
- ☐ El archivo se llama `p4_1b.pdf`; el índice y los números de figura son correctos.

## 5. Cronograma por horas

### Jueves 10 · Arranque

| Hora | Qué | Quién |
|---|---|---|
| 9:00 a 9:30 | Reunión de arranque: aprobar este plan y los escenarios del §1 | Todos |
| 9:30 a 14:00 | Clúster arriba y plantilla de manifiestos publicada | Esteban |
| 9:30 a 14:00 | Construir y etiquetar con `p4` las imágenes propias; leer la plantilla | Los demás |
| 14:00 a 20:00 | Manifiestos de los componentes propios | Todos |
| 14:00 a 20:00 | Contratos OpenAPI y AsyncAPI (Miguel) · `p4/perf` (Maicol) · diseño del circuit breaker (Camilo) | — |
| 16:00 a 20:00 | **Documento:** esqueleto de `p4/secciones/` y `build_p4.py` (Maicol); generador de diagramas (Miguel) | Maicol, Miguel |
| 20:00 a 21:00 | **Documento:** cada autor escribe la tabla de Bass de sus escenarios (§4.3, puntos 1 y 2) | Todos |
| 21:00 | Reunión de 15 min: qué quedó, qué bloquea | Todos |

### Viernes 11 · Integración y frentes técnicos

| Hora | Qué | Quién |
|---|---|---|
| 9:00 a 12:00 | Todo el sistema desplegado en k3s | Todos |
| **12:00** | **Hito 1: un voto completo por HTTPS en k3s** | Esteban verifica |
| 12:00 a 20:00 | Balanceo · caché y Service Discovery · circuit breaker · interop | Cristian · David · Camilo · Miguel |
| 18:00 a 22:00 | Línea base de rendimiento | Maicol |
| 20:00 a 22:00 | **Documento:** borrador de las cuatro vistas y de las tácticas y patrones de cada escenario | Miguel, Esteban, Camilo y los autores |
| 21:00 | Reunión de 15 min. **Si no se cumplió el hito 1, se pasa al plan B (§8)** | Todos |

### Sábado 12 · Congelamiento y pruebas

| Hora | Qué | Quién |
|---|---|---|
| 9:00 a 11:00 | NetworkPolicies, PDB, ID de correlación; mezclar los últimos PR | Cristian, Camilo, Miguel, David |
| **12:00** | **Hito 2: código congelado.** Solo se corrigen errores, con PR revisado | Todos |
| 12:00 a 20:00 | **Ventana de pruebas:** nadie despliega sin avisar en el grupo | — |
| 12:00 a 16:00 | Rendimiento 1 y 2 | Maicol (David y Cristian de apoyo) |
| 16:00 a 18:00 | Confiabilidad: pods, nodo y circuit breaker con carga constante | Camilo, Esteban |
| 16:00 a 18:00 | Seguridad S1 a S5 · evidencias de orquestación y coreografía | Cristian, Miguel |
| 18:00 a 22:00 | **Documento:** cada quien pega sus evidencias y resultados en su sección, el mismo día de la prueba | Todos |
| 21:00 | Reunión: cada evidencia revisada y en `p4/evidencias/` | Todos |

### Domingo 13 · Documento

| Hora | Qué | Quién |
|---|---|---|
| 9:00 a 12:00 | Terminar las secciones (ya tienen la tabla de Bass, las tácticas y las evidencias) y las vistas finales | Todos |
| **12:00** | **Hito 3: todas las secciones en PR** | — |
| 12:00 a 15:00 | Revisión cruzada con la lista del §4.5 y correcciones | Revisores y autores |
| 15:00 a 18:00 | Unir con `build_p4.py`, conclusiones, primer PDF completo | Esteban (Maicol de apoyo) |
| 18:00 a 20:00 | Cada quien lee el PDF entero y anota errores en un solo issue | Todos |
| 20:00 a 22:00 | Correcciones y la revisión final contra el enunciado (§4.5) | Esteban |
| **22:00** | **Hito 4: `p4_1b.pdf` final** | — |

### Lunes 14 y martes 15

- **Lunes antes de las 12:00:** Esteban sube `p4_1b.pdf` a MiCampus. Por la tarde, ensayo de la presentación: cada
  quien expone lo que lideró.
- **Martes 15:** presentación en clase, con el clúster encendido y la demo lista (votar, tumbar un pod, seguir un voto por los seis servicios).

## 6. Pruebas de rendimiento

Son lo último que se puede correr, porque dependen de todo lo demás, y por eso se **preparan desde el jueves**.

| Prueba | Configuraciones | Carga | Qué se compara |
|---|---|---|---|
| Línea base | 1 réplica del gateway y de election, sin caché | R1 del P3 (lectura, 50 a 1500 VUs) y R2 (login y voto, 10 a 200 VUs) | Punto de partida |
| **Rendimiento 1 · Load Balancer** | 1, 2 y 3 réplicas del gateway **y** de `agr-election-lo`, sin caché | R1 y R2 | Peticiones/s, p95 y errores contra el número de réplicas; reparto por réplica (`$upstream_addr`) |
| **Rendimiento 2 · Cache-Aside** | 3 réplicas, con `CACHE_ENABLED` apagada y encendida | R1 | p95 y peticiones/s; tasa de HIT; CPU de `agr-elections-db` |
| Apoyo a confiabilidad | 3 réplicas y caché encendida | `r5-steady.js`, carga constante de 3 min | Errores y tiempo de recuperación cuando se borra un pod o se apaga un nodo |

**Reglas para que los resultados sirvan:**

- **Mismo entorno en todas las corridas:** mismos nodos, red por cable, k6 siempre en la misma máquina (o como `Job`
  dentro del clúster) y nada más corriendo mientras tanto.
- **Hipótesis que hay que comprobar:** en el P3, escalar solo el gateway no subió la capacidad, porque el cuello
  estaba en `agr-election-lo` (R4). Ahora se escalan los dos, y la caché quita carga a la base.
- **Antes de cada R2** se borran las participaciones de los votantes de carga y se sube el límite de login de S4 solo
  para la prueba, como en el P3.
- **Cada corrida** se guarda en `p4/perf/results/<fecha>_<prueba>_<config>/` con el JSON de k6 y la salida de
  `kubectl get pods -o wide`. Así una gráfica nunca obliga a repetir una corrida.
- **Cada corrida importante se hace dos veces.** Si los resultados difieren en más del 10 %, se hace una tercera.

## 7. Forma de trabajo con GitHub

**Ramas:**

```text
main ─────────────────────────────────────────── (se mezcla el lunes, tag v4.0)
  └── p4 ───────────────────────────────────────  (integración)
        ├── p4-esteban   (k8s/, plataforma)
        ├── p4-cristian  (proxy, netpol, seguridad)
        ├── p4-david     (gateway, election, caché)
        ├── p4-camilo    (circuit breaker, PDB)
        ├── p4-miguel    (interop: correlación, contratos, vistas)
        └── p4-maicol    (perf, vote, broker)
```

**Flujo diario:**

```bash
git switch p4 && git pull                 # al empezar el día
git switch p4-<nombre> && git merge p4    # traer lo de los demás
# ... trabajar ...
git add <archivos> && git commit -m "feat(p4/cache): cache-aside en agr-election-lo"
git push -u origin p4-<nombre>
gh pr create --base p4 --title "..." --body "..."
```

**Reglas:**

- **Nada entra a `p4` sin PR**, y cada PR lo aprueba una persona distinta del autor: el revisor del §4.2 o quien
  colabora en el patrón. Lo mezcla el autor después de la aprobación.
- **PR pequeños**, uno por tarea de las tablas del §3. Un PR que no se revisa en 3 horas se avisa en el grupo.
- **Mensajes de commit** con prefijo y alcance: `feat(p4/<tema>)`, `fix(...)`, `docs(p4)`, `test(p4/perf)`.
- **Issues:** una por cada tarea del §3, con su responsable y la etiqueta `p4`, en un tablero de GitHub Projects con
  las columnas *Por hacer*, *En curso*, *En revisión* y *Hecho*.
- **Nunca** subir contraseñas reales ni el `.env`; solo `secrets.example.yaml`.
- **Desde el sábado a las 12:00** solo entran PR de corrección.
- El lunes, PR de `p4` a `main` y tag `v4.0`.

**Carpetas nuevas:**

| Carpeta | Contenido | Dueño |
|---|---|---|
| `k8s/` | Plantilla, base, un subdirectorio por componente, `netpol/`, `pdb/`, `deploy.sh` | Esteban (cada quien la suya) |
| `p4/interop/` | Contratos OpenAPI y AsyncAPI, scripts de trazas | Miguel |
| `p4/perf/` | Scripts k6, resultados y gráficas | Maicol |
| `p4/evidencias/` | Capturas `E-<patrón><n>_<tema>.png` | Todos |
| `p4/diagramas/` | Vistas del P4 | Miguel, Esteban, Camilo |
| `p4/secciones/` | Una sección del artefacto por archivo (§4.2): cada quien edita solo las suyas, sin conflictos | Todos |
| `artifacts/build_p4.py` | Une las secciones y genera el PDF | Maicol, luego Esteban |
| `artifacts/p4_1b.md` y `p4_1b.pdf` | Entregable (generado, no se edita a mano) | Esteban |

## 8. Riesgos y plan B

| Riesgo | Señal | Respuesta |
|---|---|---|
| El sistema no corre completo en k3s | El hito 1 no se cumple el viernes a las 21:00 | **Plan B:** en k3s solo queda el camino del voto (proxy, gateway, election, voter, vote, sus bases y el broker); lo demás sigue en Compose y se documenta como despliegue híbrido |
| La red entre los nodos falla (como en el Lab 8) | Los pods de un nodo no alcanzan a los del otro | Revisar flannel y los puertos 8472/UDP y 6443; si no se arregla, las pruebas de rendimiento se hacen en un solo nodo y solo la prueba de Cluster usa los dos |
| Las bases con PVC quedan atadas a un nodo | Un pod de base no arranca en el otro nodo | `nodeAffinity` de las bases al nodo server, y documentarlo como limitación (las bases no tienen Hot Spare) |
| Las pruebas dan resultados que no se repiten | Diferencia de más del 10 % entre corridas | Repetir con el mismo entorno; si persiste, reportar la variación en el análisis |
| Alguien queda bloqueado | No avanza en 2 horas | Avisar en el grupo; quien colabora en ese patrón (§2) ayuda |
| No se alcanza a terminar el documento | Una sección sin PR el domingo a las 12:00 | El revisor de esa sección la completa con el autor; el editor no espera para unir lo demás |
