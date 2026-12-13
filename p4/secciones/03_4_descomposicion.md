<!-- INICIO sección Camilo: 3.4 Estructura de descomposición -->

### 3.4 Estructura de descomposición

#### 3.4.1 Vista de descomposición

La vista descompone AGORA en módulos funcionales, submódulos y funcionalidades, con la relación *is part of*. Junto a
cada módulo va el componente que lo implementa. Frente al Prototipo 3 hay dos módulos nuevos: **(8) Interoperabilidad**
(IO1) y **(9) Tolerancia a fallas** (CF4). El módulo (7) Acceso seguro suma dos funcionalidades. Lo nuevo del
Prototipo 4 está resaltado.

<figure><img src="../../artifacts/p4_descomposicion.png" alt="Vista de descomposición del P4"><figcaption>Figura 4. Vista de descomposición del Prototipo 4, con las convenciones del P3. Generada con <code>.venv/bin/python p4/gen_diagramas.py descomposicion</code>.</figcaption></figure>

**Notación.** Cada caja es un elemento de la descomposición; cada línea une un elemento con aquel del que *is part of*. Debajo
de cada módulo va el componente que lo implementa. En rojo, lo nuevo del Prototipo 4; en amarillo, lo que se modificó.

#### 3.4.2 Descripción de los elementos arquitectónicos y sus relaciones

**Módulos y submódulos**

| Elemento | Tipo | Implementado en | Descripción |
|---|---|---|---|
| (1) Autenticación | Módulo | `agr-auth-lo` | Inicio de sesión, JWT y bloqueo de cuentas (S4). Sin cambios. |
| (2) Gestión de elecciones | Módulo | `agr-election-lo` | Ciclo de vida de las elecciones (2.1) y sus candidatos (2.2). Sin cambios. |
| (3) Participación | Módulo | `agr-voter-lo` | Qué votante ya votó en qué elección. Sin cambios. |
| (4) Votación | Módulo | `agr-gateway-or` y `agr-vote-lo` | Saga del voto, voto anónimo y publicación del evento. Sin cambios. |
| (5) Resultados | Módulo | `agr-results-lo` y `agr-gateway-or` | Conteo, consulta y transmisión en vivo. Sin cambios. |
| (6) Auditoría | Módulo | `agr-audit-lo`, `agr-gateway-or` y `agr-admin-fr` | Registro encadenado (6.1) y verificación de integridad (6.2) (S5). Sin cambios funcionales. |
| (7) Acceso seguro | Módulo | `agr-proxy-rp` | Canal cifrado, enrutamiento, protección del borde, límite por IP y reparto entre réplicas. **Modificado:** reparte por petición entre los pods del gateway (RD1) y agrega 7.6 y 7.7. |
| **(8) Interoperabilidad** | **Módulo nuevo** | `agr-interop-io` | Expone las elecciones y sus resultados a sistemas externos con un contrato estándar (IO1). |
| (8.1) Contrato | Submódulo | `agr-interop-io` | El contrato OpenAPI 3.1, escrito a mano y publicado por el servidor. |
| (8.2) Consulta para sistemas externos | Submódulo | `agr-interop-io` | Operaciones de solo lectura, en JSON o CSV, con llave por sistema. |
| **(9) Tolerancia a fallas** | **Módulo nuevo** | `agr-gateway-or` | Protege las llamadas del gateway a los seis servicios de lógica (CF4). |

**Funcionalidades nuevas o modificadas en el Prototipo 4** (las demás son las del Prototipo 3)

| Código | Funcionalidad | Regla de negocio |
|---|---|---|
| 7.5 | Repartir entre réplicas del gateway | Petición por petición (`least_conn`) entre los pods listos del Service *headless* del gateway, que se resuelven con el DNS del clúster. |
| 7.6 | Rechazar métodos sin revelar la tecnología | Un método que el proxy no admite (por ejemplo `TRACE`) recibe 405 en JSON, con `Allow` y los encabezados de seguridad, nunca la página de Nginx. |
| 7.7 | Enrutar y limitar a sistemas externos | `/interop/` va a `agr-interop-io` con el prefijo; máximo 10 peticiones por segundo por IP, con ráfaga de 20 (429 en RFC 9457). |
| 8.1.1 | Publicar el contrato | `GET /interop/v1/openapi.yaml`, sin llave. Un cambio que rompa a los clientes exige `/interop/v2`; agregar campos opcionales no. |
| 8.2.1 | Autenticar al sistema externo | Llave propia de cada sistema en `X-Interop-Key`, comparada en tiempo constante. Sin llave válida: 401. Los logs guardan un identificador de la llave, nunca la llave. |
| 8.2.2 | Listar elecciones | Identificador, nombre, estado (`draft`, `active`, `closed`), `is_final`, fechas RFC 3339 en UTC y número de candidatos. |
| 8.2.3 | Consultar una elección | Con sus candidatos en el orden del tarjetón. No expone campos internos (`is_open`, `created_at`). |
| 8.2.4 | Consultar resultados en JSON o CSV | Votos, porcentaje con dos decimales y puesto de cada candidato, incluidos los que no tienen votos. JSON por defecto; CSV (RFC 4180) con `Accept: text/csv` o `?format=csv`. Nunca dice quién votó. `Cache-Control: no-store`. |
| 8.2.5 | Informar errores | `application/problem+json` (RFC 9457): 400 parámetro inválido, 401, 404, 406 formato no aceptable, 503 con `Retry-After` si AGORA no responde. |
| 9.1 | Abrir el circuito de un servicio | Tras 5 fallos seguidos (timeout, conexión rechazada o 5xx) el gateway responde 503 con `Retry-After` sin llamar al servicio. Un circuito por servicio y por réplica del gateway. |
| 9.2 | Probar de nuevo | A los 10 s deja pasar una sola llamada de prueba (semiabierto): si sale bien, el circuito se cierra. |
| 9.3 | Reintentar lecturas | Solo los GET, ante 502, 503, 504 o conexión rechazada, hasta 2 veces con espera exponencial (100 ms, 200 ms). Las escrituras (voto, login) no se reintentan. |
| 9.4 | Consultar el estado de los circuitos | `GET /admin/circuits`, con la llave de administración. |

**Relaciones**

- Cada funcionalidad *is part of* un submódulo o un módulo, y cada módulo *is part of* AGORA.
- (8) Interoperabilidad usa a (2) y (5) a través del gateway, igual que la web: no los llama directamente. Llega a los
  sistemas externos a través de (7), que agrega TLS, los encabezados de seguridad y el límite 7.7.
- (9) Tolerancia a fallas protege las llamadas del gateway en (4), (5) y (6) y en las lecturas de (2). La saga de (4)
  no reintenta el voto: si el circuito del Vote Service está abierto, desmarca la participación (3.3) y responde 503.
  (8.2.5) traduce el 503 de (9) a un error RFC 9457 para el sistema externo.
- Como en el P3, las decisiones de despliegue (réplicas, Service Discovery, Cluster, autoscaling y NetworkPolicies) no
  son funciones del sistema y no aparecen en esta vista; están en las estructuras de despliegue y C&C.


<!-- FIN sección Camilo: 3.4 -->
