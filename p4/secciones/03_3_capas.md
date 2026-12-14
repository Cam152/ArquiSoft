<!-- 03_3_capas.md · Autor: Camilo según PLAN_P4 §4.2 (el borrador de p4_1b.md la asignaba a Maicol; confirmar).
     Revisor: Miguel. Esqueleto creado por Maicol. Base: la estructura por capas del P3 (artifacts/p3_1b.md §3.3 y
     p3/perf/estructura-capas.md). Plantilla de estructura del PLAN_P4 §4.3 y párrafo "Cambios frente al P3". -->

### 3.3 Estructura por capas

#### 3.3.1 Vista por capas

<!-- Figura n. Vista por capas del P4 (generador común: p4/gen_diagramas.py). -->

<!-- Figura en borrador, generada por Maicol con p4/gen_diagramas.py a partir de la vista por capas del P3 y del
     código del P4. Camilo: revisar y ajustar en vista_capas(). -->

<div class="land"><figure><img src="../../artifacts/p4_capas.png" alt="Vista por capas del P4"><figcaption>Figura 3. Vista por capas del Prototipo 4, con las convenciones del P3. Generada con <code>.venv/bin/python p4/gen_diagramas.py capas</code>.</figcaption></figure></div>

Como en el P3, la vista organiza AGORA en **niveles (tiers)** con la relación *allowed to use*: un nivel solo usa al
inmediatamente inferior, y dentro de cada nivel se muestran las **capas internas** de sus componentes. Los niveles son
los mismos del P3 (T0 a T4b). Lo que cambia en el P4 son tres componentes nuevos o modificados en sus capas
(`agr-interop-io`, el circuit breaker del gateway y la caché de `agr-election-lo`), la caché `agr-cache-db` en el
nivel de datos, el número de réplicas de cada componente (×N) y la plataforma k3s, que es transversal: todos los
niveles corren sobre ella y ella no usa a ninguno.

#### 3.3.2 Descripción de los elementos arquitectónicos y sus relaciones

**Niveles**

| Nivel | Componentes (réplicas) | Responsabilidad | Puede usar a | Cómo lo hace cumplir S3 |
|---|---|---|---|---|
| T0 · Borde | `agr-proxy-rp` (2) | Única entrada: TLS, encabezados de seguridad, límites de tamaño, de inicio de sesión y de `/interop/`, y reparto entre las réplicas del gateway (R1) | T1 (`/` y `/interop/`) y T2 (`/api/`) | Entra F1–F2 desde fuera; sale solo F21–F23 |
| T1 · Presentación | `agr-web-fr` (2), `agr-interop-io` (2, **nuevo**), `agr-admin-fr` (pod bajo demanda) | Interacción con el votante y el administrador, y el contrato para sistemas externos (IO1) | T2 | Salen solo F3 (web), F4 (CLI) y F24 (interop) hacia el gateway |
| T2 · Orquestación | `agr-gateway-or` (2) | Punto único de la API, composición de respuestas, saga del voto y circuit breaker por servicio (CF4) | T3 | Salen solo F5–F10 hacia los seis servicios |
| T3 · Lógica | `agr-auth-lo` (2), `agr-voter-lo` (2), `agr-election-lo` (3), `agr-vote-lo` (2), `agr-results-lo` (1), `agr-audit-lo` (1) | Reglas del negocio, cada servicio sobre sus propios datos | T4a y T4b | Cada servicio sale solo a su base (F11–F16), al broker (F17–F19) y, `agr-election-lo`, a la caché (F25) |
| T4a · Comunicación asíncrona | `agr-broker-as` (1) | Recibe y reparte los eventos de voto | — | Entra solo F17–F19 |
| T4b · Datos | Las seis bases `-db` y `agr-cache-db` (**nueva**, R2), una réplica cada una | Persistencia de cada servicio y la copia en caché de las consultas de elecciones | — | Cada base acepta solo a su servicio |
| Plataforma | k3s: CoreDNS (CF2), Services y `kube-proxy` (R1), NetworkPolicies (S3), probes y reemplazo de pods (CF1, CF3) | Ejecuta, encuentra, reparte y vigila los componentes | — (transversal) | — |

**Capas internas de cada componente** (en negrita lo que cambió en el Prototipo 4)

| Componente(s) | Estilo interno | Capas, de arriba hacia abajo |
|---|---|---|
| `agr-proxy-rp` | Pipeline de Nginx | Entrada (`server` 443 con el certificado del Secret y 80 que redirige) → **Filtros** (encabezados, HSTS, límite de 1 MB, `limit_req`, **405 en JSON para métodos no admitidos, 7.6**) → **Enrutamiento** (`/`, `/api/`, **`/interop/` con 10 peticiones/s por IP, 7.7**, SSE sin buffer) → **Destinos** (**`upstream agr_gateway` con `least_conn` y `resolve` sobre el Service *headless*, R1**, `agr_web` y **`agr_interop`**) |
| `agr-web-fr` | Next.js App Router con SSR | Interfaz (`app/`, `components/`) → Lógica de cliente y acceso a datos (`lib/api/server.ts`, `lib/api/browser.ts`, `lib/session.ts`, `lib/useResultsStream.ts`). Sin cambios. |
| **`agr-interop-io`** (nuevo) | **Adapter** | **Entrada** (`main.py`: rutas `/interop/v1`, llave `X-Interop-Key`) → **Traducción** (`formats.py`: JSON, CSV y errores RFC 9457) → **Cliente** (`gateway.py`, con `httpx`, hacia las rutas públicas del gateway) |
| `agr-admin-fr` | CLI por comandos | Comandos (`internal/commands/`) → Cliente HTTP (`internal/client/`). Sin cambios; en el clúster corre con `k8s/tools/agora.sh`. |
| `agr-gateway-or` | Layered | Entrada (`server.ts`, `app.ts`, `routes/`, `middleware/`, **`GET /admin/circuits`**) → Aplicación (`saga/vote.ts`, **que responde 503 y compensa si el circuito del Vote Service está abierto**, `compose/results.ts`, `sse/`) → **Integración** (`clients/`, **`clients/upstream.ts` con reintentos de lecturas y `resilience/breaker.ts`, CF4**) |
| `agr-auth-lo`, `agr-voter-lo`, `agr-election-lo` | Controller → Service → Repository | Controlador (`AuthController`, `VoterController`, `routers/elections.py`, `graphql_api.py`) → Servicio (`AuthService` con el bloqueo de S4, `VoterService`, `services.py`) → **Repositorio y modelo** (`VoterAuthRepository`, `BallotRepository`, `models.py`, `database.py`, **`cache.py` con Cache-Aside, R2**) |
| `agr-vote-lo` | Layered con publicación de eventos | `internal/handler/` → `internal/service/` → `repository/` (MongoDB), `publisher/` (AMQP), `outbox/`. Sin cambios. |
| `agr-results-lo`, `agr-audit-lo` | Layered event-driven (HTTP + AMQP) | Entrada (`handler.rs`, `consumer.rs`, `Controllers/`, `Consumers/`) → Servicio (`service.rs`, `hub.rs`, `HashChain` de S5) → Repositorio (`repository.rs` con Redis, `Repositories/` con MongoDB). Sin cambios. |

**Relaciones**

- *Allowed to use* entre niveles: T0 → T1 → T2 → T3 → T4. Como en el P3, la única excepción es T0, que usa a T1
  (`/` y ahora `/interop/`) y a T2 (`/api/`) por el mismo origen.
- **El adaptador está en T1 y no en T2:** igual que la web, solo usa la API pública del gateway (F24) y no llega a los
  servicios de lógica ni a las bases. Así un sistema externo nunca se salta la orquestación.
- La caché `agr-cache-db` está en T4b porque solo la usa un componente de T3 (`agr-election-lo`); ningún otro nivel la
  alcanza (F25).
- T3 usa T4a para publicar y consumir eventos y T4b para persistir; cada servicio solo ve su base.
- Dentro de cada componente, cada capa solo usa a la siguiente.
- En el P3 la regla la hacían cumplir las redes de Docker; en el P4 la hacen cumplir 22 NetworkPolicies con
  `default-deny` (S3), que se aplican a cada pod sin importar en qué nodo quede.

#### 3.3.3 Descripción de los patrones arquitectónicos utilizados

| Patrón | Cómo se aplica |
|---|---|
| **Arquitectura por niveles (n-tier)** | Cinco niveles (borde, presentación, orquestación, lógica y un nivel inferior con mensajería y datos) con *allowed to use* hacia abajo. |
| **Layering relajado en el borde** | T0 puede usar T1 y T2 directamente; es la única excepción y la acotan las rutas `/`, `/interop/` y `/api/`. |
| **Niveles alineados con zonas de red** | Cada nivel es una zona de S3, ahora definida con NetworkPolicies en lugar de redes de Docker; la red impide saltarse un nivel. |
| **Pipes and filters** | En el proxy cada petición pasa por etapas fijas: entrada TLS, filtros, enrutamiento y destino. |
| **Layered** | Dentro de cada componente, entrada, lógica y acceso a datos están separados y dependen en un solo sentido. |
| **Adapter** (nuevo) | `agr-interop-io` traduce la API interna del gateway al contrato externo (IO1), sin cambiar a ninguno de los dos. |
| **Circuit Breaker** (nuevo) | En la capa de integración del gateway, entre T2 y T3 (CF4). |
| **Cache-Aside** (nuevo) | En la capa de repositorio de `agr-election-lo`, entre T3 y T4b (R2). |
| **Niveles sin estado replicados** | T0, T1, T2 y la mayoría de T3 no guardan estado en el proceso, así que corren con 2 o 3 réplicas (CF1) y se reparten entre nodos. |
| **Base de datos por servicio** | En T4b cada base pertenece a un único servicio de T3. |

**Cambios frente al P3.** Los niveles y su orden no cambian. Cambia lo que hay dentro: T1 suma el adaptador de
interoperabilidad, T2 suma el circuit breaker en su capa de integración, T3 suma la caché en la capa de repositorio
de `agr-election-lo`, T4b suma `agr-cache-db` y el proxy de T0 suma el reparto por `least_conn`, el enrutamiento de
`/interop/` y el 405 en JSON. Las redes de Docker que separaban los niveles se reemplazan por NetworkPolicies, y todos
los niveles pasan a correr con réplicas sobre la plataforma k3s, que aparece como un elemento transversal.
