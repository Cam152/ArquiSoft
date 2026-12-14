<p align="center">
  <img src="artifacts/AGORA_logo.png" alt="AGORA, sistema de votación electrónica" width="320">
</p>

# AGORA: sistema de votación electrónica (Prototipo 3; Prototipo 4 en desarrollo)

**AGORA** es un sistema distribuido de votación electrónica para elecciones estudiantiles. Un votante entra a
`https://localhost`, inicia sesión con su documento y su clave, ve las elecciones abiertas, vota **una vez en cada
elección** y sigue los resultados, que se actualizan solos mientras la votación está abierta. Quien administra crea,
abre y cierra elecciones desde una consola de comandos. El voto es **anónimo**: el sistema sabe quién votó y qué se
votó, pero ningún dato permite unir las dos cosas.

Proyecto del equipo **1b** para el curso Arquitectura de Software (UNAL, 2026-II, prof. Jeisson Andrés Vergara Vargas).
El Prototipo 3 rediseña la arquitectura con foco en **seguridad** y **rendimiento**. El artefacto de la entrega es
[`artifacts/p3_1b.md`](artifacts/p3_1b.md) (exportado como `p3_1b.pdf`).
El plan del Prototipo 4 está en la [sección Prototipo 4](#prototipo-4-en-desarrollo).

## Prototipo 4 (en desarrollo)

> Las secciones 1 a 13 describen el sistema tal como quedó en el Prototipo 3, que es el punto de partida. El trabajo
> del Prototipo 4 se hace en ramas `p4/<nombre>` y entra a `main` por Pull Request.

**Objetivo.** Rediseñar la arquitectura para **confiabilidad** (alta disponibilidad, resiliencia y tolerancia a
fallos), **rendimiento y escalabilidad** e **interoperabilidad**, manteniendo los cinco escenarios de seguridad del
Prototipo 3.

**Entregas.** Artefacto `p4_1b.pdf` (exportado de `artifacts/p4_1b.md`) en MiCampus el **lunes 14 de diciembre de
2026**. Presentación en clase el **martes 15 de diciembre**.

### Qué pide el enunciado

| Atributo | Escenario | Patrón |
|---|---|---|
| Rendimiento y escalabilidad | RD1 | **Load Balancer**, con pruebas de rendimiento |
| Rendimiento y escalabilidad | RD2 (R2 en el PLAN_P4) | Definido por el equipo: **Cache-Aside** (Redis `agr-cache-db` delante de `agr-elections-db`), como en `p4/PLAN_P4.md` §1 |
| Confiabilidad | CF1 | **Replication** (Hot, Warm o Cold Spare) |
| Confiabilidad | CF2 | **Service Discovery** |
| Confiabilidad | CF3 | **Cluster** |
| Confiabilidad | CF4 | Definido por el equipo: **Circuit Breaker + Retry** |
| Interoperabilidad | IO1 | Definido por el equipo |
| Seguridad | S1–S5 | Los del Prototipo 3, garantizados de nuevo tras el rediseño |

El artefacto lleva las mismas secciones del Prototipo 3 (equipo, sistema y las cuatro estructuras) y, por cada
atributo de calidad, sus escenarios, tácticas y patrones. Rendimiento incluye además el análisis de las pruebas.

### Decisión de arquitectura: AGORA sobre Kubernetes (k3s)

AGORA pasa de Docker Compose en un solo equipo a un **clúster k3s de dos nodos**, como el del Laboratorio 8 (rama
`lab8`). Kubernetes da directamente los patrones de confiabilidad que pide el enunciado: réplicas que se reconcilian
solas (Replication), nombres DNS estables para cada servicio (Service Discovery), reparto entre réplicas (Load
Balancer) y reprogramación de pods cuando cae un nodo (Cluster). Docker Compose se mantiene para el desarrollo local.

Cada componente pasa a un objeto de Kubernetes. Cuántas réplicas tiene depende de si guarda estado:

| Componente | Objeto | Réplicas | Por qué |
|---|---|---|---|
| `agr-proxy-rp` | Deployment + Service `LoadBalancer` (443 y 80) | 2 · **Hot Spare** | Única entrada; no guarda estado |
| `agr-web-fr`, `agr-gateway-or` | Deployment + Service | 2–3 · **Hot Spare** | No guardan estado: la sesión viaja en el JWT |
| `agr-auth-lo`, `agr-voter-lo`, `agr-election-lo` | Deployment + Service | 2 · **Hot Spare** | Su estado está en la base; todas las réplicas de auth comparten `JWT_SECRET` |
| `agr-vote-lo` | Deployment + Service | 2 · **Hot Spare** | Si dos réplicas publican el mismo evento, resultados y auditoría lo ignoran (`event_id`) |
| `agr-results-lo` | Deployment + Service | 1 | Los resultados en vivo se reparten en memoria (`hub.rs`): con dos réplicas, cada navegador vería solo la mitad de los votos. Replicarlo exige repartir los eventos por Redis Pub/Sub |
| `agr-audit-lo` | Deployment + Service | 1 · **Cold Spare** | La cadena de S5 necesita un solo escritor; si cae, Kubernetes lo vuelve a crear |
| Seis bases y `agr-broker-as` | StatefulSet + volumen | 1 | Replicar PostgreSQL, MongoDB o RabbitMQ dentro del clúster queda fuera del alcance; se documenta como límite. Para los votos, CF3 demuestra aparte un clúster de datos: `agr-votes-db` como MongoDB *Replica Set* de 3 nodos ([`p4/cf3/`](p4/cf3/README.md)) |
| `agr-admin-fr` | Pod bajo demanda (`kubectl run`) | — | Se ejecuta solo cuando el administrador lo usa |

Condiciones que salen del Laboratorio 8:

- **Red entre nodos.** En el Lab 8 las peticiones que caían en un pod del otro nodo no respondían. AGORA no funciona
  así, porque el gateway llama a servicios que pueden estar en el otro nodo. Hay que reinstalar k3s con
  `--flannel-iface tailscale0` (o con `--flannel-backend wireguard-native`) y comprobar la comunicación entre pods de
  nodos distintos antes de desplegar.
- **Tiempo de desalojo.** Kubernetes espera 300 s antes de mover los pods de un nodo caído. El plan era bajarlo con
  `tolerations` (`tolerationSeconds: 30`); no se aplicó en `k8s/`, así que rige el valor por defecto (ver CF3 en el
  artefacto).
- **Plan B.** Si la red entre los dos equipos no se estabiliza, el clúster se monta con **k3d** (k3s de tres nodos
  dentro de Docker en un solo equipo) y la caída de un nodo se simula con `docker stop`.

### Escenarios propuestos

**Rendimiento y escalabilidad**

| # | Patrón | Qué se construye | Cómo se prueba |
|---|---|---|---|
| RD1 | **Load Balancer** | El proxy reparte entre las réplicas del gateway con un Service *headless* (reparto por petición, con `keepalive`); `kube-proxy` reparte para los demás servicios. Se replica también `agr-election-lo`, el cuello de botella que encontró el R4 del Prototipo 3 | k6 con 1, 2 y 3 réplicas del gateway y de `agr-election-lo`: peticiones por segundo, p95 y tasa de error |
| RD2 | **Cache-Aside** | Redis `agr-cache-db` delante de `agr-elections-db` en `agr-election-lo` (`app/cache.py`): TTL de 5 s, invalidación al cambiar una elección y `CACHE_ENABLED` para encenderla o apagarla sin reconstruir la imagen | k6 con la carga de lectura y 3 réplicas, con la caché apagada y encendida: p95, peticiones por segundo, tasa de HIT y CPU de `agr-elections-db` |

**Confiabilidad**

| # | Patrón | Qué se construye | Cómo se prueba |
|---|---|---|---|
| CF1 | **Replication** (Hot y Cold Spare) | Réplicas según la tabla anterior, `podAntiAffinity` para repartirlas entre nodos y `readinessProbe`/`livenessProbe` a partir de los healthchecks actuales | Con k6 corriendo, se borra un pod del gateway o de `agr-election-lo`: tasa de error durante la falla y tiempo de reemplazo. Se contrasta con `agr-audit-lo` (Cold Spare) |
| CF2 | **Service Discovery** | Un Service por componente; los servicios se llaman por nombre (`http://agr-auth-lo:8081`), resuelto por CoreDNS | Se reemplazan pods y se escalan réplicas: cambian las IP (`kubectl get endpoints`), pero los nombres no y el sistema sigue funcionando |
| CF3 | **Cluster** | Clúster k3s de dos nodos con las réplicas repartidas entre ellos y, para la persistencia de los votos, un clúster MongoDB *Replica Set* (`rs-agora`) de 3 nodos (1 `PRIMARY` + 2 `SECONDARY`) con *heartbeats*, elección por quórum y *write concern* `majority` (`p4/cf3/docker-compose.cf3.yml`) | Se detiene de golpe el `PRIMARY` (`mongo-node1`) en plena votación: tiempo hasta elegir un nuevo `PRIMARY` (≤ 12 s), escrituras durante la caída y resincronización al volver el nodo, con 0 votos perdidos |
| CF4 | **Circuit Breaker + Retry** | En `agr-gateway-or`: tras varios fallos seguidos hacia un servicio, el circuito se abre y el gateway responde 503 de inmediato en lugar de esperar el tiempo máximo; después de un tiempo prueba de nuevo (semiabierto). Reintento con espera creciente solo en operaciones de lectura | Se detiene un servicio: latencia de las respuestas de error antes (espera el tiempo máximo) y después (respuesta inmediata), y recuperación automática al volver el servicio |

**Interoperabilidad**

| # | Opciones | Por definir |
|---|---|---|
| IO1 | **A.** Exponer los resultados de una elección a un sistema externo en un formato estándar (REST documentado con OpenAPI, o SOAP), con un componente adaptador. **B.** Formalizar el evento `VoteRegistered`, que ya intercambian servicios en Go, Rust y C#, como modelo canónico con esquema, y agregar un consumidor en otro lenguaje | Confirmar con el profesor si la interoperabilidad debe ser con el sistema de otro equipo |

**Seguridad: cómo se mantiene cada escenario en Kubernetes**

| Escenario | En k3s |
|---|---|
| S1 · Secure Channel | El certificado pasa a un Secret `kubernetes.io/tls` montado en el proxy |
| S2 · Reverse Proxy | Solo el proxy tiene Service `LoadBalancer`; todos los demás son `ClusterIP`. El `resolver` de Nginx pasa al DNS del clúster. Se desactiva Traefik (`--disable traefik`) |
| S3 · Network Segmentation | Las redes de Docker no existen en Kubernetes: la segmentación se rehace con **NetworkPolicies** (denegar todo por defecto y permitir solo los flujos F1–F22 de `p3/s3/flujos-permitidos.md`). La matriz de alcanzabilidad se repite entre pods |
| S4 · Fuerza bruta | `externalTrafficPolicy: Local` para conservar la IP real del cliente; el límite por IP cuenta por réplica del proxy y se documenta |
| S5 · Auditoría | Sin cambios: `agr-audit-lo` sigue con una sola réplica. `AUDIT_CHAIN_KEY` pasa a un Secret |

Las credenciales y llaves pasan de `docker-compose.yml` a Secrets, y las imágenes de los componentes propios se
publican en GitHub Container Registry para que los dos nodos puedan descargarlas.

### Reparto del trabajo

Cada integrante escribe los manifiestos de Kubernetes de sus propios componentes (sección 13) y entrega código,
evidencias y su parte del documento:

| Integrante | Tarea | Qué entrega | Sección del documento |
|---|---|---|---|
| David | CF4 · Circuit Breaker + Retry | Circuit breaker y reintentos en `agr-gateway-or` (`src/clients/upstream.ts`) con sus pruebas unitarias; funciona igual en Docker Compose y en k3s. Evidencias en `p4/cf4/`: un servicio detenido, respuesta inmediata con el circuito abierto y recuperación al volver el servicio | CF4 |
| Esteban | CF3 · Cluster e infraestructura | Clúster k3s de dos nodos con la red entre pods funcionando; carpeta `k8s/` base (namespace, ConfigMaps, Secrets, StatefulSets de bases y broker); clúster MongoDB *Replica Set* de 3 nodos para los votos (`p4/cf3/docker-compose.cf3.yml`). Evidencias en `p4/cf3/`: nodos del clúster, caída del `PRIMARY`, escritura durante la caída y recuperación sin pérdida | CF3, estructura de despliegue, equipo y sistema, consolidación y exportación a PDF |
| Miguel | CF1 · Replication y CF2 · Service Discovery | Imágenes de todos los componentes propios en GHCR desde CI; réplicas, `podAntiAffinity` y probes en los Deployments. Evidencias en `p4/cf1/` y `p4/cf2/` | CF1, CF2 y estructura C&C |
| Cristian | Seguridad en el borde y RD1 · Load Balancer | Proxy en k3s: Service `LoadBalancer`, Service *headless* del gateway, Secret TLS, `resolver` del clúster y `externalTrafficPolicy`. Verificación de S1, S2 y S4 en `p4/seguridad/` | S1, S2 y S4 en Kubernetes, RD1 (patrón) |
| Maicol | Pruebas de rendimiento y RD2 · Cache-Aside | k6 contra el clúster para RD1 y RD2; Cache-Aside en `agr-election-lo` con `agr-cache-db`. Resultados y gráficas en `p4/perf/` y evidencias en `p4/evidencias/rendimiento/` | RD1 (pruebas y análisis), RD2 y estructura por capas |
| Camilo | S3 en Kubernetes e IO1 · Interoperabilidad | NetworkPolicies a partir de `p3/s3/flujos-permitidos.md` y la matriz de alcanzabilidad entre pods en `p4/seguridad/s3/`; escenario de interoperabilidad en `p4/io1/`. S5 verificado en el clúster | S3 y S5 en Kubernetes, IO1 y estructura de descomposición |

### Avance

| Escenario | Estado | Evidencia |
|---|---|---|
| CF4 · Circuit Breaker + Retry | En `main` (PR #22). Pruebas del gateway 47/47 y verificación de punta a punta 13/13: con un servicio congelado, el gateway pasa de esperar ≈ 5 s a responder 503 en ≈ 25 ms, y se recupera solo cuando el servicio vuelve | [`p4/cf4/`](p4/cf4/README.md) |
| CF1 · Replication | En la rama `p4/miguel`. Verificado en un clúster k3d de 3 nodos (un solo equipo): seis servicios con 2 réplicas en nodos distintos; al eliminar un pod bajo carga de lecturas, 0 % de error en gateway, election y web, los tres probados (recuperación de 10 a 16 s); `agr-results-lo` (1 réplica) tuvo 16,90 % de error y recuperó su réplica en 13 s; `agr-audit-lo` recuperó la suya en 32 s. Pendiente: la causa de 10 reinicios de `agr-audit-lo` y medir la cadena de auditoría con eventos (se probó con 0) | [`p4/cf1/`](p4/cf1/README.md) |
| CF2 · Service Discovery | En la rama `p4/miguel`. Verificado en k3d de 3 nodos: 15 de 15 nombres resuelven por DNS; al reemplazar todos los pods cambian las IP de los endpoints pero no el nombre ni la ClusterIP del gateway, y login, elecciones y resultados responden por nombre antes y después, también con el gateway escalado a 3 réplicas. No incluye el proxy (Cristian) | [`p4/cf2/`](p4/cf2/README.md) |
| S3 · Network Segmentation en k3s | Rama `p4/camilo`. 21 NetworkPolicies (`default-deny` y un flujo por política). Matriz entre pods en k3d: caminos no autorizados **283 → 0**, los 21 flujos permitidos abiertos y pods de AGORA con internet **19 → 0**; con las políticas, el flujo completo por HTTPS pasa 8/8 | [`p4/seguridad/s3/`](p4/seguridad/s3/README.md) |
| S5 · Auditoría en k3s | Rama `p4/camilo`. 5/5 ataques detectados con el `seq` exacto, 0 falsos positivos; al borrar el pod de `agr-audit-lo` con eventos llegando, 0 eventos perdidos (Cold Spare). Se corrigió `agr-audit-db`, que corría sin autenticación | [`p4/seguridad/s5/`](p4/seguridad/s5/README.md) |
| IO1 · API de resultados para sistemas externos | Rama `p4/camilo`. Adaptador `agr-interop-io` con contrato OpenAPI 3.1, JSON o CSV y errores RFC 9457. Cliente externo 17/17, Schemathesis 304/304, pruebas 29/29; con un servicio caído responde 503 con `Retry-After` | [`p4/io1/`](p4/io1/README.md) |
| R2 · Cache-Aside (RD2) | Rama `p4-maicol`. `agr-election-lo/app/cache.py`: Redis `agr-cache-db`, TTL 5 s, invalidación al crear, editar, abrir o cerrar, `CACHE_ENABLED` sin reconstruir y `X-Cache: HIT/MISS/BYPASS`; falla abierta si Redis cae. Pruebas 20/20 (8 nuevas). En k3d: HIT entre réplicas, invalidación con la CLI, apagado sin reconstruir, 200 con la caché caída y F25 bloqueando a los demás pods. `agr-election-lo` pasa a 3 réplicas | [`p4/evidencias/integracion_k3d/`](p4/evidencias/integracion_k3d/) |
| Pruebas de rendimiento (línea base, R1 y R2) | Rama `p4-maicol`. `p4/perf/`: k6 del P3 adaptado al clúster, `run-all.sh` con la tabla del PLAN_P4 §6, `r5-steady.js` para C1, C3 y C4, gráficas y `RESUMEN.md`. **Pendiente la corrida oficial en el clúster de dos equipos** | [`p4/perf/`](p4/perf/README.md) |
| Artefacto | Rama `p4-maicol`. Secciones en `p4/secciones/` con el índice del PLAN_P4 §4.2; `artifacts/build_p4.py` genera `artifacts/p4_1b.md` y `p4_1b.pdf` (`--check` lista lo pendiente) | [`artifacts/build_p4.py`](artifacts/build_p4.py) |
| CF3 · Cluster | En `main`. Clúster k3s de dos nodos (`agora-control` y `agora-worker`) en `Ready`, StatefulSets con PVC `Bound` y comunicación entre pods de nodos distintos. Clúster MongoDB *Replica Set* `rs-agora` de 3 nodos en una topología aparte con Docker Compose (`p4/cf3/docker-compose.cf3.yml`): al detener `mongo-node1` (`PRIMARY`), `mongo-node2` ya era `PRIMARY` a los 12 s, aceptó una escritura de prueba durante la caída y `mongo-node1` volvió como `SECONDARY` con los 2 documentos de prueba (0 perdidos). Las escrituras se hacen con `mongosh` directo a la base, no por el flujo de voto de AGORA | [`p4/cf3/`](p4/cf3/README.md) |
| RD1, S1, S2 y S4 en k3s | En desarrollo | — |

### Forma de trabajo

- **Ramas.** Cada integrante trabaja en `p4/<nombre>` y todo entra a `main` por Pull Request.
- **Estructura.** Los manifiestos van en `k8s/` (`base/`, `data/`, `apps/` y `policies/`) y las
  evidencias en `p4/<escenario>/`.
- **Orden de integración.** Primero el clúster y `k8s/base` + `k8s/data` (Esteban), luego los Deployments de cada
  componente (todos) y después lo que depende de ellos: NetworkPolicies, caché y pruebas. CF4 no depende del
  clúster y puede integrarse en cualquier momento.
- **Un PR está listo cuando** el sistema se despliega en el clúster, se puede iniciar sesión, votar y ver los
  resultados en vivo por `https://`, y las evidencias y la sección del documento están en su lugar.
- **Laboratorios.** Las ramas `lab7` y `lab8` se integran a `main`, y `reliability-component/` pasa a `lab8/`.

### Decisiones pendientes

1. Si la presentación se hace con dos equipos físicos o con el plan B (k3d).
2. ~~Qué opción de interoperabilidad se toma (IO1).~~ Se tomó la **A**: API de resultados para sistemas externos con
   contrato OpenAPI y un adaptador (`agr-interop-io`, [`p4/io1/`](p4/io1/README.md)).
3. Si `agr-results-lo` se replica, repartiendo los eventos por Redis Pub/Sub, o se deja con una réplica como límite
   documentado.

---

## Contenido

1. [Qué hace el sistema](#1-qué-hace-el-sistema)
2. [Arquitectura](#2-arquitectura)
3. [Seguridad](#3-seguridad)
4. [Rendimiento y escalabilidad](#4-rendimiento-y-escalabilidad)
5. [Cómo ejecutarlo](#5-cómo-ejecutarlo)
6. [CLI de administración](#6-cli-de-administración)
7. [API del gateway](#7-api-del-gateway)
8. [Cómo funciona un voto](#8-cómo-funciona-un-voto)
9. [Variables de entorno](#9-variables-de-entorno)
10. [Pruebas e integración continua](#10-pruebas-e-integración-continua)
11. [Problemas frecuentes](#11-problemas-frecuentes)
12. [Estructura del repositorio](#12-estructura-del-repositorio)
13. [Equipo](#13-equipo)

---

## 1. Qué hace el sistema

| Actor | Función | Dónde |
|---|---|---|
| Votante | Iniciar sesión con documento y clave (token JWT de 1 hora) | Web |
| Votante | Ver las elecciones abiertas y sus candidatos | Web |
| Votante | Votar una vez por elección | Web |
| Votante | Ver los resultados en vivo | Web |
| Administrador | Crear, editar y eliminar elecciones en borrador; agregar y quitar candidatos | CLI |
| Administrador | Abrir (con al menos dos candidatos) y cerrar elecciones | CLI |
| Administrador | Consultar resultados y la auditoría, y **verificar que la auditoría no fue alterada** | CLI |
| Sistema | **Bloquear 15 minutos** una cuenta tras cinco claves erradas y **limitar los intentos por IP** | Proxy y `agr-auth-lo` |

Dos garantías guían el diseño:

- **Una persona, un voto por elección.** La participación se guarda con la llave (`voter_id`, `election_id`); el
  segundo intento en la misma elección se rechaza con 409.
- **Voto anónimo.** *Quién votó* (`agr-voters-db`) y *qué se votó* (`agr-votes-db`) están en bases distintas, de
  servicios distintos y en redes distintas. El voto solo guarda la elección, el candidato y la hora redondeada, con un
  identificador aleatorio.

## 2. Arquitectura

### 2.1 Componentes

18 componentes en contenedores: 10 propios, en seis lenguajes, y 8 de software existente. Siguen la convención
`agr-<nombre>-<nivel>`: `-rp` borde, `-fr` presentación, `-io` interoperabilidad (P4), `-or` orquestación, `-lo`
lógica, `-as` asincronía y `-db` datos. El nombre es el mismo de la carpeta y del servicio en `docker-compose.yml`.

| Componente | Tecnología | Puerto interno | Responsable | Qué hace |
|---|---|---|---|---|
| `agr-proxy-rp` | Nginx (Alpine 3.22) | 443, 80 | Cristian (S2), Miguel (S1), Esteban (S4) | Única entrada: TLS, enrutamiento, encabezados de seguridad, límites |
| `agr-web-fr` | TypeScript, Next.js (SSR) | 3000 | Cristian | Aplicación web del votante |
| `agr-admin-fr` | Go, Cobra | — (bajo demanda) | Maicol | CLI `agora` del administrador |
| `agr-interop-io` | Python, FastAPI | 8006 | Camilo | IO1 (P4): API de resultados para sistemas externos (OpenAPI 3.1, JSON o CSV); lee del gateway |
| `agr-gateway-or` | TypeScript, Node.js 22 | 8080 | David | API Gateway, BFF y saga del voto; circuit breaker por servicio (CF4); sin estado (1 a N réplicas) |
| `agr-auth-lo` | Java 21, Spring Boot | 8081 | Esteban | Inicio de sesión, JWT y bloqueo de cuentas |
| `agr-voter-lo` | Java 21, Spring Boot | 8001 | Camilo | Participación: quién ya votó en qué elección |
| `agr-election-lo` | Python, FastAPI, Strawberry | 8000 | David | Elecciones y candidatos (REST y GraphQL) |
| `agr-vote-lo` | Go | 8002 | Maicol | Voto anónimo y evento `VoteRegistered` (outbox) |
| `agr-results-lo` | Rust (axum) | 8004 | Miguel | Conteo y resultados en vivo (SSE) |
| `agr-audit-lo` | C#, .NET 10 | 8005 | Camilo | Auditoría encadenada con HMAC-SHA256 y su verificación |
| `agr-broker-as` | RabbitMQ 3.13 | 5672, 15672 | Maicol | Exchange `agora.votes` (fanout), colas quorum y cartas muertas |
| `agr-auth-db` | PostgreSQL 16 | 5432 | Esteban | Votantes, claves e intentos fallidos |
| `agr-voters-db` | PostgreSQL 16 | 5432 | Camilo | Participaciones (`ballots_cast`) |
| `agr-elections-db` | PostgreSQL 16 | 5432 | David | Elecciones y candidatos |
| `agr-votes-db` | MongoDB 7 (*Replica Set* de 3 nodos en CF3) | 27017 | Maicol, Esteban (CF3) | Votos anónimos |
| `agr-results-db` | Redis 7 | 6379 | Miguel | Conteos |
| `agr-audit-db` | MongoDB 7 | 27017 | Camilo | Eventos de auditoría |

### 2.2 Vista de componentes y conectores

![Vista C&C](artifacts/p3_cc.png)

- El **navegador** solo habla con `agr-proxy-rp` por HTTPS. El proxy envía `/` a la web y `/api/...` al gateway
  (quitando `/api`). Ni la web ni el gateway publican puertos.
- La **web** arma las páginas en su servidor (SSR) llamando al gateway por la red interna. Desde el navegador salen el
  inicio de sesión, el voto y la suscripción a los resultados en vivo, siempre por el proxy.
- La **CLI** llama al gateway por la red interna; las rutas `/admin/...` no se exponen hacia fuera.
- El **gateway** es el único que llama a los servicios de lógica, y los servicios no se llaman entre sí.
- **RabbitMQ** reparte `VoteRegistered` a resultados y auditoría; cada servicio de lógica tiene su propia base.

Las demás vistas (despliegue, capas y descomposición) están en el [artefacto](artifacts/p3_1b.md).

### 2.3 Redes (S3)

| Red | `internal` | Contenedores |
|---|---|---|
| `agr-public-net` | no (publica 443 y 80) | `agr-proxy-rp` |
| `agr-edge-net` | sí | proxy, web, CLI y gateway |
| `agr-back-net` | sí | gateway y los seis servicios de lógica |
| `agr-<x>-data-net` (6) | sí | cada servicio con su base |
| `agr-bus-net` | sí | broker, `agr-vote-lo`, `agr-results-lo`, `agr-audit-lo` |
| `agr-mgmt-net` | no (publica `127.0.0.1:15672`) | `agr-broker-as` |

Solo se publican **443** (HTTPS), **80** (redirige a HTTPS) y **127.0.0.1:15672** (consola de RabbitMQ, solo desde
el mismo equipo). El diseño completo de flujos permitidos está en
[`p3/s3/flujos-permitidos.md`](p3/s3/flujos-permitidos.md).

## 3. Seguridad

| # | Escenario | Patrón | Qué se hizo | Evidencia |
|---|---|---|---|---|
| S1 | Alguien en la red captura el documento, la clave o el token | **Secure Channel** | TLS 1.2/1.3 en el proxy, 80 → 301 a HTTPS, HSTS. Certificado de desarrollo fuera de Git y de la imagen | [`p3/s1/`](p3/s1/) |
| S2 | Un atacante habla directo con la web o el gateway | **Reverse Proxy** | `agr-proxy-rp` como única entrada; oculta `Server`, `X-Powered-By` y `X-Nextjs-*`; seis encabezados de seguridad; máximo 1 MB; `/api/admin` → 404 | [`p3/s2/`](p3/s2/) |
| S3 | Un servicio comprometido alcanza bases ajenas o internet | **Network Segmentation** | Once redes, nueve `internal`. Caminos no autorizados: **108 → 0**; contenedores con internet: **15 → 2** | [`p3/s3/`](p3/s3/) |
| S4 | Fuerza bruta contra el inicio de sesión | **Rate Limiting + Account Lockout** | 5 intentos por minuto por IP en el proxy (429) y bloqueo de la cuenta 15 minutos al quinto fallo en `agr-auth-lo` (423) | [`p3/s4/`](p3/s4/) |
| S5 | Alguien con acceso a la base cambia la auditoría | **Tamper-evident Log** | Cada evento encadenado con HMAC-SHA256; `agora audit verify` detecta **5 de 5** tipos de alteración con el evento exacto | [`p3/s5/`](p3/s5/) |

Cómo repetir cada verificación, con AGORA levantado y desde la raíz del repositorio:

| Escenario | Comando |
|---|---|
| S1 | `powershell -ExecutionPolicy Bypass -File .\p3\s1\verificar-tls.ps1` y `.\p3\s1\capturar-trafico.ps1` |
| S2 | `powershell -ExecutionPolicy Bypass -File .\p3\s2\verificar-proxy.ps1` |
| S3 | `bash p3/s3/verify-segmentation.sh p3/s3/matriz_proxy.txt` (Git Bash) |
| S4 | `bash p3/s4/test-brute-force.sh` (Git Bash; al final desbloquea la cuenta 1001) |
| S5 | `powershell -ExecutionPolicy Bypass -File .\p3\s5\verificar-auditoria.ps1` |

## 4. Rendimiento y escalabilidad

Pruebas de carga con **k6** (corre en un contenedor). Detalle, scripts y resultados en [`p3/perf/`](p3/perf/README.md).

| Prueba | Resultado |
|---|---|
| R1 · Lectura (`GET /elections` + `GET /results/{id}`, 50 a 1500 usuarios) | Hasta **~1050 peticiones/s sin errores**. La rodilla está entre 500 y 1000 usuarios; el límite es `agr-election-lo` |
| R2 · Escritura (inicio de sesión + voto, 10 a 200 usuarios) | **~110 votos/s sin errores**. La saga tarda menos de 40 ms (p95); lo caro es BCrypt en `agr-auth-lo` |
| R3 · Costo de la seguridad (sin proxy contra con proxy) | El proxy cuesta **~2 %** de capacidad. Su primera versión fallaba con 61 % de errores; se corrigió con `keepalive` |
| R4 · Escalabilidad (1 contra 3 réplicas del gateway) | El reparto es parejo (un tercio cada una), pero la capacidad no sube: el gateway no es el cuello de botella |

```bash
p3/perf/run-all.sh        # R1 a R4 completos (~25 min), desde la raíz del repo, en Linux o WSL
```

## 5. Cómo ejecutarlo

### 5.1 Requisitos

- Docker Desktop (o Docker Engine) con Docker Compose v2.
- Git Bash en Windows, para los scripts `.sh`.
- Los puertos 80 y 443 libres. Si el 80 está ocupado, ver la [sección 11](#11-problemas-frecuentes).

### 5.2 Primera vez

```powershell
# 1. Certificado de desarrollo de S1 (una sola vez por equipo; queda en p3/s1/certs, fuera de Git)
& "C:\Program Files\Git\bin\bash.exe" p3/s1/gen-certs.sh
#    Sin Git Bash, el mismo script corre dentro de Docker:
#    docker run --rm -v "${PWD}:/repo" -w /repo alpine sh -c "apk add --no-cache openssl bash >/dev/null && bash p3/s1/gen-certs.sh"

# 2. Construir y levantar todo (espera a que los 17 contenedores estén sanos)
docker compose up -d --build --wait

# 3. Comprobar
docker compose ps
```

Luego se abre **https://localhost**. El navegador avisa que el certificado no es de confianza porque es autofirmado:
se acepta en "Avanzado" → "Continuar". El tráfico va cifrado igual.

### 5.3 Datos de prueba

| Qué | Valor |
|---|---|
| Votantes | Documentos **1001** a **1005**, todos con la clave **123456** |
| Elección abierta | 1 · "Elección de representante estudiantil 2026" (Ana Torres, Luis Herrera, Camila Duarte) |
| Elección en borrador | 2 · "Consulta sobre el horario de laboratorios" |
| Elección cerrada | 3 · "Elección de monitores 2025-II" |
| Llave de administración | `dev-admin-key` (la usa la CLI) |
| Consola de RabbitMQ | http://127.0.0.1:15672, usuario `agora`, clave `agora` |

### 5.4 Operación diaria

```powershell
docker compose up -d --wait            # levantar (sin reconstruir)
docker compose logs -f agr-proxy-rp    # ver las peticiones que llegan
docker compose down                    # detener, conservando los datos
docker compose down -v                 # detener y BORRAR los datos (vuelven los datos de prueba al levantar)
docker compose up -d --wait --scale agr-gateway-or=3   # gateway con 3 réplicas detrás del proxy
```

## 6. CLI de administración

La CLI `agora` corre en su propio contenedor (perfil `tools`), por la red interna:

```powershell
docker compose run --rm agr-admin-fr <comando>
```

| Comando | Qué hace |
|---|---|
| `elections list [--status draft\|active\|closed]` | Lista las elecciones |
| `elections show <id>` | Muestra una elección con sus candidatos |
| `elections create --name "..." [--description "..."] [--starts ...] [--ends ...]` | Crea una elección en borrador |
| `elections update <id> [--name ...] [--description ...]` | Edita una elección en borrador |
| `elections delete <id> [-y]` | Elimina una elección en borrador |
| `elections open <id>` / `elections close <id>` | Abre (requiere 2 candidatos) o cierra la votación |
| `candidates add --election <id> --name "..." [--description "..."]` | Agrega un candidato (solo en borrador) |
| `candidates remove --election <id> --candidate <id>` | Quita un candidato (solo en borrador) |
| `results show <id>` | Resultados de una elección |
| `audit list [--election <id>] [--limit 50]` | Eventos de auditoría |
| `audit verify` | Verifica la cadena de auditoría (S5); termina con código 1 si fue alterada |

Todos aceptan `--json`. Ejemplo completo:

```powershell
docker compose run --rm agr-admin-fr elections create --name "Elección 2026" --description "Prueba"
docker compose run --rm agr-admin-fr candidates add --election 4 --name "Ana Torres"
docker compose run --rm agr-admin-fr candidates add --election 4 --name "Luis Herrera"
docker compose run --rm agr-admin-fr elections open 4
docker compose run --rm agr-admin-fr audit verify
```

## 7. API del gateway

Desde fuera se llega por `https://localhost/api/...`; dentro de Docker, por `http://agr-gateway-or:8080/...`.

| Método y ruta | Quién la usa | Qué hace |
|---|---|---|
| `POST /auth/login` | Navegador | Documento y clave → JWT. 401 clave errada, **423 cuenta bloqueada**, **429 demasiados intentos (proxy)** |
| `POST /graphql`, `GET /graphql` | Web (SSR) | Elecciones con sus candidatos |
| `GET /elections`, `GET /elections/{id}` | Web, CLI | Elecciones |
| `POST /votes` | Navegador | Votar (JWT en `Authorization`). 201, 409 si ya votó |
| `GET /results/{id}` | Web, CLI | Conteos con nombres y porcentajes |
| `GET /results/{id}/stream` | Navegador | Resultados en vivo (SSE) |
| `POST /admin/elections`, `PATCH`/`DELETE /admin/elections/{id}` | CLI | Administración de elecciones (`X-API-Key`) |
| `POST /admin/elections/{id}/candidates`, `DELETE .../candidates/{cid}` | CLI | Candidatos |
| `POST /admin/elections/{id}/activate`, `.../close` | CLI | Abrir y cerrar |
| `GET /admin/audit`, `GET /admin/audit/verify` | CLI | Auditoría y su verificación |
| `GET /admin/circuits` | Operación | Estado del circuit breaker de cada servicio: `closed`, `open` o `half_open`, fallos seguidos y rechazos (CF4) |
| `GET /health` | Docker | Healthcheck |

Las rutas `/admin/...` solo funcionan por la red interna: en el proxy, `/api/admin/...` responde 404.

Los sistemas externos no usan esta API sino la de IO1, `https://localhost/interop/v1/...`, con su propio contrato
([`agr-interop-io/openapi/resultados-v1.yaml`](agr-interop-io/openapi/resultados-v1.yaml)) y una llave en
`X-Interop-Key` (ver [`agr-interop-io/`](agr-interop-io/README.md)).

Si un servicio falla 5 veces seguidas, el gateway abre su circuito y durante 10 s responde **503 con `Retry-After`**
sin llamarlo. Pasado ese tiempo deja pasar una llamada de prueba y, si sale bien, vuelve a la normalidad. Las lecturas
(GET) que fallan por un error pasajero se reintentan hasta 2 veces; las escrituras nunca (ver
[`p4/cf4/`](p4/cf4/README.md)).

## 8. Cómo funciona un voto

1. El navegador envía `POST /api/votes` con el JWT. El proxy lo reenvía al gateway como `POST /votes`.
2. El gateway pide a `agr-auth-lo` validar el token, comprueba en `agr-election-lo` que la elección esté abierta y el
   candidato le pertenezca, marca la participación en `agr-voter-lo` (409 si ya votó) y guarda el voto en
   `agr-vote-lo` con una `Idempotency-Key`.
3. Si guardar el voto falla de forma confirmada, el gateway **compensa** desmarcando la participación (saga). Si el
   circuito de `agr-vote-lo` está abierto, el voto no sale del gateway: se compensa igual y el votante recibe 503 con
   el aviso de que su voto no quedó registrado.
4. `agr-vote-lo` publica `VoteRegistered` en el exchange `agora.votes` (con outbox, por si el broker no está).
5. RabbitMQ entrega una copia a `agr-results-lo`, que suma el voto en Redis y lo transmite por SSE, y otra a
   `agr-audit-lo`, que lo guarda encadenado al evento anterior. Ambos ignoran eventos repetidos (`event_id`).

## 9. Variables de entorno

Todas tienen un valor por defecto en `docker-compose.yml`; para cambiarlas se copia `.env.example` a `.env`.

| Variable | Por defecto | Uso |
|---|---|---|
| `ADMIN_API_KEY` | `dev-admin-key` | Llave de administración (gateway, election y CLI) |
| `SERVICE_API_KEY` | `dev-service-key` | Llave entre el gateway y los servicios |
| `AUDIT_CHAIN_KEY` | `dev-audit-chain-key-change-me-...` | Llave del HMAC de la auditoría (S5); mínimo 32 caracteres, solo la recibe `agr-audit-lo` |
| `LOGIN_RATE`, `LOGIN_BURST` | `5r/m`, `5` | Límite de inicio de sesión por IP en el proxy (S4) |
| `INTEROP_API_KEYS` | `dev-interop-key-0123456789` | Llaves de los sistemas externos para `/interop/v1` (IO1), separadas por comas; mínimo 16 caracteres cada una |
| `PROXY_HTTP_PORT` | `80` | Puerto del equipo para el 80 del proxy, si está ocupado |
| `CORS_ORIGINS` | `https://localhost` | Orígenes permitidos en el gateway |
| `CB_FAILURE_THRESHOLD`, `CB_RESET_TIMEOUT_MS` | `5`, `10000` | Circuit breaker del gateway: fallos seguidos que abren el circuito (`0` lo desactiva) y milisegundos que queda abierto (CF4) |
| `RETRY_MAX`, `RETRY_BASE_MS` | `2`, `100` | Reintentos de las lecturas del gateway y espera antes del primero, que se duplica en cada uno (CF4) |
| `NEXT_PUBLIC_GATEWAY_URL` | `/api` | URL de la API para el navegador (mismo origen) |
| `GATEWAY_INTERNAL_URL` | `http://agr-gateway-or:8080` | URL del gateway para el servidor de la web |
| `*_DB_USER`, `*_DB_PASSWORD`, `BROKER_*`, `RESULTS_DB_PASSWORD` | ver `.env.example` | Credenciales propias de cada base y del broker |
| `SEED_DATA` | `true` | Carga las elecciones de ejemplo |

En producción, las llaves y claves irían en un gestor de secretos y el certificado lo firmaría una autoridad
reconocida.

## 10. Pruebas e integración continua

El flujo [`.github/workflows/ci.yml`](.github/workflows/ci.yml) corre en cada push:

- Pruebas unitarias de cada componente: vote (Go), CLI (Go), election (Python), voter (Java), audit (.NET),
  gateway (Node), web (Next.js) y results (Rust).
- Prueba del sistema completo: genera el certificado, levanta todo con `docker compose up --wait` y comprueba por
  `https://localhost` la web, la salud del gateway, las elecciones y los resultados; que 3000 y 8080 no estén
  publicados; que `/api/admin` responda 404; la redirección 301, HSTS y TLS 1.2/1.3; la consola de RabbitMQ; la CLI y
  `agora audit verify`.

Prueba de punta a punta de `agr-vote-lo` con sus dependencias reales:

```bash
./agr-vote-lo/e2e/run.sh      # usa docker-compose.yml + docker-compose.test.yml
```

Verificación del circuit breaker con AGORA levantado (Git Bash; congela `agr-election-lo` y mide cada fase):

```bash
bash p4/cf4/verificar-cf4.sh
```

## 11. Problemas frecuentes

| Síntoma | Solución |
|---|---|
| `agr-proxy-rp` no arranca: "Faltan los certificados de S1" | Generar el certificado (paso 1 de la sección 5.2) |
| El puerto 80 está ocupado | Crear `.env` con `PROXY_HTTP_PORT=8088` y entrar igual por `https://localhost` |
| Al levantar: "network ... has incorrect label" o redes viejas del Prototipo 2 | `docker compose down --remove-orphans` y `docker network rm arquisoft_agr-front arquisoft_agr-back arquisoft_agr-data` |
| "Documento o clave incorrectos" con 1001 / 123456 en una base antigua | `docker compose exec -T agr-auth-db psql -U postgres -d agr_auth_db -c "ALTER TABLE voters ADD COLUMN IF NOT EXISTS failed_attempts integer NOT NULL DEFAULT 0, ADD COLUMN IF NOT EXISTS locked_until timestamp(6);"` |
| La cuenta quedó bloqueada (423) | Esperar 15 minutos o `docker compose exec -T agr-auth-db psql -U postgres -d agr_auth_db -c "UPDATE voters SET failed_attempts=0, locked_until=NULL WHERE document='1001';"` |
| "Demasiados intentos de ingreso" (429) | Esperar un minuto (límite por IP del proxy) |
| "Ya votaste en esta elección" | Es correcto: cada votante vota una vez. Usar otro documento o `docker compose down -v` para empezar de cero |
| Respuestas 503 "... no está disponible en este momento" con `Retry-After` | El circuito de ese servicio está abierto (CF4): falló 5 veces seguidas. Revisar el servicio con `docker compose ps` y sus logs; cuando vuelve, el gateway se recupera solo en 10 s o menos. Estado: `docker compose exec -T agr-gateway-or sh -c 'wget -qO- --header "X-API-Key: $ADMIN_API_KEY" http://localhost:8080/admin/circuits'` |
| PowerShell: "npm.ps1 cannot be loaded because running scripts is disabled" | Usar `npm.cmd` en lugar de `npm` (por ejemplo `npm.cmd test`) o correr el comando en Git Bash |
| El navegador muestra "No seguro" | Es el certificado autofirmado de desarrollo; el tráfico va cifrado |
| Desarrollar la web con `npm run dev` | El gateway ya no publica el 8080: publicarlo solo en el equipo con un `docker-compose.override.yml` local (ver `agr-web-fr/.env.development`) |

## 12. Estructura del repositorio

```text
.
├── agr-proxy-rp/          Nginx: reverse proxy, TLS y límites (S1, S2, S4)
├── agr-web-fr/            Web del votante (Next.js)
├── agr-admin-fr/          CLI de administración (Go)
├── agr-interop-io/        API de resultados para sistemas externos (FastAPI, IO1) y su contrato OpenAPI
├── agr-gateway-or/        API Gateway (Node.js)
├── agr-auth-lo/           Autenticación y bloqueo de cuentas (Spring Boot)
├── agr-voter-lo/          Participación (Spring Boot)
├── agr-election-lo/       Elecciones y candidatos (FastAPI)
├── agr-vote-lo/           Votos anónimos (Go)
├── agr-results-lo/        Resultados en vivo (Rust)
├── agr-audit-lo/          Auditoría encadenada (.NET)
├── agr-broker-as/         RabbitMQ con su topología
├── k8s/                   Manifiestos de Kubernetes: base, data, apps (CF1 y CF2) y policies (S3)
├── docker-compose.yml     Despliegue completo: 18 servicios, 11 redes, 7 volúmenes
├── docker-compose.test.yml  Prueba de punta a punta de agr-vote-lo
├── .env.example           Variables de entorno
├── artifacts/             Artefactos de las entregas (p3_1b.md, p2_1b.md, p4_1b.md generado y build_p4.py)
├── p3/                    Evidencias del Prototipo 3
│   ├── s1/  … s5/         Un escenario de seguridad por carpeta: scripts, antes y después
│   └── perf/              Pruebas de rendimiento R1 a R4, resultados y gráficas
└── p4/                    Evidencias del Prototipo 4, una carpeta por escenario
    ├── cf1/               Replication: verificación, evidencia y registros de carga
    ├── cf2/               Service Discovery: verificación y evidencia
    ├── cf4/               Circuit Breaker + Retry: verificación, evidencia y capturas
    ├── io1/               Interoperabilidad: sistema externo, verificación y evidencia
    ├── perf/              Pruebas de rendimiento: línea base, R1 Load Balancer y R2 Cache-Aside (k6)
    ├── secciones/         Una sección del artefacto p4_1b por archivo (PLAN_P4 §4.2)
    ├── evidencias/        Evidencias del P4 (integracion_k3d/: prueba de integración de la rama completa)
    └── seguridad/         S1–S5 en k3s (s3/: matriz entre pods; s5/: ataques a la auditoría)
```

## 13. Equipo

| Integrante | Componentes | Prototipo 3 |
|---|---|---|
| David Fernando Benjumea Mora | `agr-gateway-or`, `agr-election-lo`, `agr-elections-db` | S3 · Network Segmentation |
| Esteban Prieto Lugo | `agr-auth-lo`, `agr-auth-db` | S4 · Bloqueo de cuentas y límite de inicio de sesión |
| Maicol Sebastián Olarte Ramírez | `agr-vote-lo`, `agr-votes-db`, `agr-broker-as`, `agr-admin-fr` | Rendimiento y escalabilidad (R1–R4) |
| Camilo Borja Rojas | `agr-voter-lo`, `agr-voters-db`, `agr-audit-lo`, `agr-audit-db`, `agr-interop-io` (P4) | S5 · Auditoría a prueba de alteraciones |
| Cristian Felipe Moreno Gomez | `agr-web-fr`, `agr-proxy-rp` | S2 · Reverse Proxy |
| Miguel Angel Zamudio Villa | `agr-results-lo`, `agr-results-db` | S1 · Secure Channel |
