<!-- INICIO sección Camilo: 4.4 Interoperabilidad -->

### 4.4 Interoperabilidad

El enunciado deja el escenario de interoperabilidad a elección del equipo. AGORA tiene un caso real: los resultados
de una elección estudiantil interesan a otros sistemas de la universidad (el de información académica, el portal de
bienestar o el de la representación estudiantil). Hasta el Prototipo 3, la única forma de obtenerlos era la API
interna del gateway, hecha para la web de AGORA. No tiene contrato publicado, su forma cambia entre prototipos, mezcla
rutas públicas con las del voto y la administración, y solo habla JSON.

El Prototipo 4 agrega un componente adaptador, **`agr-interop-io`**, que publica las elecciones y sus resultados con
un **contrato estándar y versionado**: OpenAPI 3.1, JSON o CSV (RFC 4180), fechas RFC 3339 y errores RFC 9457. El
adaptador entra por el proxy, así que S1 y S2 siguen valiendo, y lee del gateway, como la web.

#### 4.4.1 Escenario de interoperabilidad

**IO1 · Un sistema externo obtiene los resultados de una elección en un formato estándar, sin conocer AGORA por
dentro**

| Parte | Descripción |
|---|---|
| **Fuente** | Un sistema externo de la universidad, por ejemplo el de información académica, que publica los resultados de las elecciones estudiantiles en su portal. Lo desarrolla otro equipo y solo conoce el contrato publicado. |
| **Estímulo** | Pide la lista de elecciones y los resultados de una de ellas, en JSON para su aplicación o en CSV para una hoja de cálculo. A veces con datos inválidos (un id que no existe, un formato que AGORA no ofrece, una llave vencida) o mientras AGORA tiene un servicio caído. |
| **Artefacto** | `agr-interop-io` (2 réplicas), su contrato `openapi/resultados-v1.yaml`, la ruta `/interop/` de `agr-proxy-rp` y el gateway. |
| **Entorno** | Operación normal en el clúster k3s, con una elección abierta (resultados cambiando) y otras cerradas. El sistema externo se integra antes de ejecutarse, a partir del contrato. |
| **Respuesta** | AGORA publica su contrato en una URL fija. Responde cada petición válida con datos que cumplen el contrato, en el formato pedido, y cada petición inválida con un error RFC 9457 que dice qué pasó. Si un servicio interno está caído, responde rápido `503` con `Retry-After`, en vez de un error genérico o una espera larga. Nunca entrega datos de los votantes. |
| **Medida de la respuesta** | 100 % de las respuestas cumplen el contrato: 17 de 17 comprobaciones de un cliente externo que solo usa el contrato y 304 de 304 peticiones generadas a partir del contrato por Schemathesis. El CSV y el JSON de cada elección tienen los mismos votos. 5 de 5 casos de error (401, 401, 404, 406 y 400) en RFC 9457. Con `agr-results-lo` caído, 8 de 8 respuestas `503` con `Retry-After`, en unos 0,1 s una vez abierto el circuito de CF4, y recuperación sola a los 11 s de volver el servicio. 0 cambios en los servicios de lógica. |

#### 4.4.2 Tácticas arquitectónicas aplicadas

Bass, Clements y Kazman agrupan las tácticas de interoperabilidad en *Locate* (encontrar el servicio) y *Manage
Interfaces* (orquestar y adaptar interfaces).

| Táctica | Categoría | Cómo se aplica |
|---|---|---|
| **Discover Service** | Locate | El contrato se publica en una URL conocida (`/interop/v1/openapi.yaml`, sin llave), y con él la dirección del servidor, las operaciones y los esquemas. El sistema externo se integra leyéndolo. Dentro del clúster, el proxy encuentra al adaptador por su nombre en el DNS (CF2). |
| **Tailor Interface** | Manage Interfaces | El adaptador agrega lo que el sistema externo necesita y la API interna no tiene: CSV, fechas en RFC 3339 UTC, puesto de cada candidato, `is_final` y errores RFC 9457. También quita lo que no debe ver: campos internos (`is_open`, `created_at`) y conteos de candidatos que ya no existen. |
| **Orchestrate** | Manage Interfaces | Para los resultados, el adaptador consulta la elección (candidatos, número, estado) y los conteos en el gateway, y los une en una sola respuesta. El gateway, a su vez, orquesta `agr-election-lo` y `agr-results-lo`. |

Tácticas de otros atributos que el escenario necesita:

| Táctica | Atributo | Cómo se aplica |
|---|---|---|
| **Authenticate Actors** | Seguridad | Cada sistema externo tiene su llave en `X-Interop-Key`. Se puede revocar una sin afectar a las demás. Las llaves están en un Secret propio, `agr-interop-keys`. |
| **Limit Exposure** | Seguridad | Solo lectura y solo conteos: el contrato no tiene ninguna operación que devuelva datos de votantes. La NetworkPolicy del adaptador solo le permite llegar al gateway. |
| **Detect Service Denial** | Seguridad | El proxy limita `/interop/` a 10 peticiones por segundo por IP: un sistema externo que consulte en un ciclo no satura AGORA durante la votación. |
| **Circuit Breaker / Retry** (CF4) | Confiabilidad | El adaptador hereda el circuito del gateway y traduce su `503` a RFC 9457, conservando el `Retry-After`. |

#### 4.4.3 Patrones arquitectónicos aplicados

**Adapter.** Un componente intermedio que convierte la interfaz de un sistema en la que espera otro, sin cambiar
ninguno de los dos.

- **Dónde está en AGORA.** `agr-interop-io` (Python 3.12 y FastAPI, puerto 8006). `app/formats.py` es el único lugar
  donde el modelo interno se une con el formato externo. `app/gateway.py` llama a las mismas rutas públicas del
  gateway que usan la web y la CLI (`GET /elections`, `/elections/{id}` y `/results/{id}`). Corre como Deployment de 2
  réplicas (Hot Spare) con su Service `agr-interop-io:8006` (`k8s/apps/agr-interop-io.yaml`). En Docker Compose está
  en `agr-edge-net`, junto a la web.
- **Por qué un componente nuevo y no rutas nuevas en el gateway.** El gateway es el punto de entrada de la web y su
  API puede cambiar con ella. El contrato externo debe mantenerse estable entre versiones de AGORA. Separarlos deja que
  cada uno cambie a su ritmo, y que el adaptador se escale, se limite o se apague sin tocar el camino del voto.

**Contrato publicado y versionado (*contract-first*, OpenAPI 3.1).** La interfaz se define primero en un documento
estándar, legible por máquinas, y la implementación se comprueba contra él.

- **Dónde está en AGORA.** `agr-interop-io/openapi/resultados-v1.yaml` se escribe a mano. El servicio lo publica tal
  cual y no expone la documentación automática de FastAPI, para que no haya dos contratos. Las 29 pruebas del adaptador
  validan cada respuesta contra los esquemas del contrato y corren en CI. La versión va en la ruta (`/interop/v1`) y en
  cada respuesta (`schema_version: "1.0"`).
- **Lo que encontró la verificación.** Schemathesis halló dos fallas que las pruebas escritas a mano no habían
  cubierto. Un id mayor que un entero de PostgreSQL respondía 503 en vez de 404. Y `TRACE` respondía la página HTML de
  Nginx, que dice "nginx", en todo el sitio. Las dos se corrigieron: el contrato declara el `maximum` del id, y el
  proxy responde un 405 JSON propio, lo que también refuerza S2.

**Riesgos que quedan.** Las llaves son estáticas: una llave filtrada sirve hasta que se revoca. OAuth 2.0 con
credenciales de cliente evitaría compartir un secreto fijo. El límite de 10 peticiones por segundo cuenta por IP y por
réplica del proxy. El contrato usa estándares de la web, no uno del dominio electoral; adoptar el NIST SP 1500-100
(*Election Results Common Data Format*) queda fuera del alcance.

#### 4.4.4 Verificación

Medido el 2026-12-11 en un clúster k3d de 3 nodos (k3s v1.31.5), con las 21 NetworkPolicies aplicadas y dos réplicas
del adaptador. Comando: `bash p4/io1/verificar-io1.sh` (evidencia en `p4/io1/evidencia_io1.txt`).

- **Figura 11.** Un sistema externo consume la API usando solo el contrato (`p4/io1/sistema_externo.py`). Archivo:
  `p4/io1/E-IO1_sistema_externo.png`.
- **Figura 12.** Schemathesis contra la API viva. Archivo: `p4/io1/E-IO1_schemathesis.png`.
- **Figura 13.** Respuesta del sistema externo con `agr-results-lo` caído y recuperación. Archivo:
  `p4/io1/E-IO1_falla.png`.

| Prueba | Esperado | Obtenido | ¿Cumple? |
|---|---|---|:-:|
| Contrato publicado en `/interop/v1/openapi.yaml` | OpenAPI 3.1 válido | 3.1.0, válido | Sí |
| Lista, elección y resultados de las 3 elecciones, contra el contrato | 100 % cumplen | 17 de 17 | Sí |
| CSV y JSON de la misma elección | mismos votos | iguales en las 3 | Sí |
| Errores: sin llave, llave falsa, id inexistente, `Accept` no soportado, `format` inválido | 401, 401, 404, 406, 400 en RFC 9457 | los 5 | Sí |
| Schemathesis (coverage, fuzzing y stateful, todas las comprobaciones) | 0 fallas | 304 de 304 | Sí |
| `agr-results-lo` caído | 503 RFC 9457 con `Retry-After` | 8 de 8; ~0,1 s con el circuito abierto | Sí |
| `agr-results-lo` de vuelta | 200 sin intervención | a los 11 s | Sí |
| Datos de votantes en alguna respuesta | 0 | 0 (el contrato no los tiene) | Sí |

<!-- FIN sección Camilo: 4.4 -->
