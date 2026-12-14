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
| Rendimiento y escalabilidad | RD2 | Definido por el equipo: **Autoscaling** |
| Confiabilidad | CF1 | **Replication** (Hot, Warm o Cold Spare) |
| Confiabilidad | CF2 | **Service Discovery** |
| Confiabilidad | CF3 | **Cluster** |
| Confiabilidad | CF4 | Definido por el equipo: **Circuit Breaker + Retry** |
| Interoperabilidad | IO1 | Definido por el equipo |
| Seguridad | S1–S5 | Los del Prototipo 3, garantizados de nuevo tras el rediseño |

El artefacto lleva las mismas secciones del Prototipo 3 (equipo, sistema y las cuatro estructuras) y, por cada
atributo de calidad, sus escenarios, tácticas y patrones. Rendimiento incluye además el análisis de las pruebas.

### Decisión de arquitectura: AGORA sobre Kubernetes (k3s) y Clúster de Datos

AGORA pasa de Docker Compose en un solo equipo a un **clúster k3s de dos nodos**, como el del Laboratorio 8 (rama
`lab8`), complementado con un **clúster de persistencia con estado (MongoDB Replica Set)** para garantizar la
disponibilidad de los votos. Kubernetes da directamente los patrones de confiabilidad sin estado: réplicas que se
reconcilian solas (Replication), nombres DNS estables para cada servicio (Service Discovery) y reparto entre réplicas
(Load Balancer). Docker Compose se mantiene para el desarrollo local y las pruebas aisladas de resiliencia.

Cada componente pasa a un objeto de Kubernetes o clúster de datos. Cuántas réplicas tiene depende de si guarda estado:

| Componente | Objeto | Réplicas | Por qué |
|---|---|---|---|
| `agr-proxy-rp` | Deployment + Service `LoadBalancer` (443 y 80) | 2 · **Hot Spare** | Única entrada; no guarda estado |
| `agr-web-fr`, `agr-gateway-or` | Deployment + Service | 2–3 · **Hot Spare** | No guardan estado: la sesión viaja en el JWT |
| `agr-auth-lo`, `agr-voter-lo`, `agr-election-lo` | Deployment + Service | 2 · **Hot Spare** | Su estado está en la base; todas las réplicas de auth comparten `JWT_SECRET` |
| `agr-vote-lo` | Deployment + Service | 2 · **Hot Spare** | Si dos réplicas publican el mismo evento, resultados y auditoría lo ignoran (`event_id`) |
| `agr-results-lo` | Deployment + Service | 1 | Los resultados en vivo se reparten en memoria (`hub.rs`): con dos réplicas, cada navegador vería solo la mitad de los votos. Replicarlo exige repartir los eventos por Redis Pub/Sub |
| `agr-audit-lo` | Deployment + Service | 1 · **Cold Spare** | La cadena de S5 necesita un solo escritor; si cae, Kubernetes lo vuelve a crear |
| `agr-votes-db` (CF3) | MongoDB Replica Set (`rs-agora`) + volumen | 3 (1 `PRIMARY` + 2 `SECONDARY`) | Clúster activo/pasivo con quórum y *failover* automático ($\le 12\text{ s}$) para garantizar $RPO = 0$ en los votos |
| Otras bases y `agr-broker-as` | StatefulSet + volumen | 1 | Replicar las demás bases PostgreSQL, Redis o RabbitMQ queda fuera del alcance; se documenta como límite |
| `agr-admin-fr` | Pod bajo demanda (`kubectl run`) | — | Se ejecuta solo cuando el administrador lo usa |

Condiciones que salen del Laboratorio 8 y del diseño del clúster:

- **Red entre nodos.** En el Lab 8 las peticiones que caían en un pod del otro nodo no respondían. AGORA no funciona
  así, porque el gateway llama a servicios que pueden estar en el otro nodo. Hay que reinstalar k3s con
  `--flannel-iface tailscale0` (o con `--flannel-backend wireguard-native`) y comprobar la comunicación entre pods de
  nodos distintos antes de desplegar.
- **Clúster con estado (CF3).** Para la persistencia crítica de votos (`agr-vote-lo`), se implementó un *MongoDB
  Replica Set* (`rs-agora`) de 3 nodos (`1 PRIMARY + 2 SECONDARY`) con *heartbeats* cada 2 s, elección automática por
  quórum ($\le 12\text{ s}$) y resincronización de *oplog* al reincorporarse el nodo caído, asegurando cero pérdida de
  votos confirmados ($RPO = 0$).
- **Plan B.** Si la red entre los dos equipos no se estabiliza, el clúster se monta con **k3d** (k3s de tres nodos
  dentro de Docker en un solo equipo) y la caída de un nodo se simula con `docker stop`.

### Escenarios propuestos

**Rendimiento y escalabilidad**

| # | Patrón | Qué se construye | Cómo se prueba |
|---|---|---|---|
| RD1 | **Load Balancer** | El proxy reparte entre las réplicas del gateway con un Service *headless* (reparto por petición, con `keepalive`); `kube-proxy` reparte para los demás servicios. Se replica también `agr-election-lo`, el cuello de botella que encontró el R4 del Prototipo 3 | k6 con 1, 2 y 3 réplicas del gateway y de `agr-election-lo`: peticiones por segundo, p95 y tasa de error |
| RD2 | **Autoscaling** | `HorizontalPodAutoscaler` sobre el gateway y `agr-election-lo` (metrics-server viene con k3s), con `requests` de CPU en cada Deployment | k6 con carga creciente: las réplicas suben solas bajo carga y bajan al terminar |

**Confiabilidad**

| # | Patrón | Qué se construye | Cómo se prueba |
|---|---|---|---|
| CF1 | **Replication** (Hot y Cold Spare) | Réplicas según la tabla anterior, `podAntiAffinity` para repartirlas entre nodos y `readinessProbe`/`livenessProbe` a partir de los healthchecks actuales | Con k6 corriendo, se borra un pod del gateway o de `agr-election-lo`: tasa de error durante la falla y tiempo de reemplazo. Se contrasta con `agr-audit-lo` (Cold Spare) |
| CF2 | **Service Discovery** | Un Service por componente; los servicios se llaman por nombre (`http://agr-auth-lo:8081`), resuelto por CoreDNS | Se reemplazan pods y se escalan réplicas: cambian las IP (`kubectl get endpoints`), pero los nombres no y el sistema sigue funcionando |
| CF3 | **Cluster** | Clúster MongoDB *Replica Set* (`rs-agora`) de 3 nodos (`1 PRIMARY + 2 SECONDARY`) con *heartbeats* cada 2 s, elección por quórum y *write concern: majority* para `agr-vote-lo` | Se detiene abruptamente el nodo `PRIMARY` (`mongo-node1`) durante una votación: tiempo de *failover* hasta elegir nuevo `PRIMARY` ($\le 12\text{ s}$), continuidad de escritura y resincronización con 0 votos perdidos |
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
| Esteban | CF3 · Cluster e infraestructura | Clúster MongoDB *Replica Set* de 3 nodos (`p4/cf3/docker-compose.cf3.yml`) con *failover* automático y resincronización; carpeta `k8s/` base (namespace, ConfigMaps, Secrets, StatefulSets de bases y broker). Evidencias en `p4/cf3/`: caída del nodo `PRIMARY`, continuidad de escritura y recuperación sin pérdida de datos | CF3, estructura de despliegue, equipo y sistema, consolidación y exportación a PDF |
| Miguel | CF1 · Replication y CF2 · Service Discovery | Imágenes de todos los componentes propios en GHCR desde CI; réplicas, `podAntiAffinity` y probes en los Deployments. Evidencias en `p4/cf1/` y `p4/cf2/` | CF1, CF2 y estructura C&C |
| Cristian | Seguridad en el borde y RD1 · Load Balancer | Proxy en k3s: Service `LoadBalancer`, Service *headless* del gateway, Secret TLS, `resolver` del clúster y `externalTrafficPolicy`. Verificación de S1, S2 y S4 en `p4/seguridad/` | S1, S2 y S4 en Kubernetes, RD1 (patrón) |
| Maicol | Pruebas de rendimiento y RD2 · Autoscaling | k6 contra el clúster para RD1; `HorizontalPodAutoscaler` y `requests` de CPU para RD2. Resultados y gráficas en `p4/rd1/` y `p4/rd2/` | RD1 (pruebas y análisis), RD2 y estructura por capas |
| Camilo | S3 en Kubernetes e IO1 · Interoperabilidad | NetworkPolicies a partir de `p3/s3/flujos-permitidos.md` y la matriz de alcanzabilidad entre pods en `p4/seguridad/s3/`; escenario de interoperabilidad en `p4/io1/`. S5 verificado en el clúster | S3 y S5 en Kubernetes, IO1 y estructura de descomposición |

### Avance

| Escenario | Estado | Evidencia |
|---|---|---|
| CF4 · Circuit Breaker + Retry | En `main` (PR #22). Pruebas del gateway 47/47 y verificación de punta a punta 13/13: con un servicio congelado, el gateway pasa de esperar ≈ 5 s a responder 503 en ≈ 25 ms, y se recupera solo cuando el servicio vuelve | [`p4/cf4/`](p4/cf4/README.md) |
| CF1 · Replication | En la rama `p4/miguel`. Verificado en un clúster k3d de 3 nodos (un solo equipo): seis servicios con 2 réplicas en nodos distintos; al eliminar un pod bajo carga de lecturas, 0 % de error en gateway, election y web, los tres probados (recuperación de 10 a 16 s); `agr-results-lo` (1 réplica) tuvo 16,90 % de error y recuperó su réplica en 13 s; `agr-audit-lo` recuperó la suya en 32 s. Pendiente: la causa de 10 reinicios de `agr-audit-lo` y medir la cadena de auditoría con eventos (se probó con 0) | [`p4/cf1/`](p4/cf1/README.md) |
| CF2 · Service Discovery | En la rama `p4/miguel`. Verificado en k3d de 3 nodos: 15 de 15 nombres resuelven por DNS; al reemplazar todos los pods cambian las IP de los endpoints pero no el nombre ni la ClusterIP del gateway, y login, elecciones y resultados responden por nombre antes y después, también con el gateway escalado a 3 réplicas. No incluye el proxy (Cristian) | [`p4/cf2/`](p4/cf2/README.md) |
| CF3 · Cluster | Implementado y verificado (8/8 fases OK). Clúster MongoDB *Replica Set* (`rs-agora`) de 3 nodos (`1 PRIMARY + 2 SECONDARY`) para `agr-vote-lo`: al detener `mongo-node1` (`PRIMARY`), el clúster promovió automáticamente a `mongo-node2` en $\le 12\text{ s}$, aceptó nuevos votos en estado degradado y resincronizó todo el *oplog* al reiniciar `mongo-node1` sin pérdida de datos ($RPO = 0$) | [`p4/cf3/`](p4/cf3/README.md) |
| RD1, RD2, IO1 y S1–S5 en k3s | En desarrollo | — |

### Forma de trabajo

- **Ramas.** Cada integrante trabaja en `p4/<nombre>` y todo entra a `main` por Pull Request.
- **Estructura.** Los manifiestos van en `k8s/` (`base/`, `data/`, `apps/`, `policies/` y `autoscaling/`) y las
  evidencias en `p4/<escenario>/`.
- **Orden de integración.** Primero el clúster y `k8s/base` + `k8s/data` (Esteban), luego los Deployments de cada
  componente (todos) y después lo que depende de ellos: NetworkPolicies, autoscaling y pruebas. CF3 y CF4 cuentan con
  topologías autocontenidas verificables independientemente.
- **Un PR está listo cuando** el sistema se despliega en el clúster, se puede iniciar sesión, votar y ver los
  resultados en vivo por `https://`, y las evidencias y la sección del documento están en su lugar.
- **Laboratorios.** Las ramas `lab7` y `lab8` se integran a `main`, y `reliability-component/` pasa a `lab8/`.

### Decisiones pendientes

1. Si la presentación se hace con dos equipos físicos o con el plan B (k3d).
2. Qué opción de interoperabilidad se toma (IO1).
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

17 componentes en contenedores: 9 propios, en seis lenguajes, y 8 de software existente. Siguen la convención
`agr-<nombre>-<nivel>`: `-rp` borde, `-fr` presentación, `-or` orquestación, `-lo` lógica, `-as` asincronía y
`-db` datos. El nombre es el mismo de la carpeta y del servicio en `docker-compose.yml`.

| Componente | Tecnología | Puerto interno | Responsable | Qué hace |
|---|---|---|---|---|
| `agr-proxy-rp` | Nginx (Alpine 3.22) | 443, 80 | Cristian (S2), Miguel (S1), Esteban (S4) | Única entrada: TLS, enrutamiento, encabezados de seguridad, límites |
| `agr-web-fr` | TypeScript, Next.js (SSR) | 3000 | Cristian | Aplicación web del votante |
| `agr-admin-fr` | Go, Cobra | — (bajo demanda) | Maicol | CLI `agora` del administrador |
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
| `agr-votes-db` | MongoDB 7 (Clúster Replica Set en CF3) | 27017 | Maicol / Esteban (CF3) | Votos anónimos con replicación de estado y *failover* automático |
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