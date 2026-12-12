# IO1 · Interoperabilidad: API de resultados para sistemas externos

Responsable: Camilo. Componente: [`agr-interop-io/`](../../agr-interop-io/README.md). Contrato:
[`agr-interop-io/openapi/resultados-v1.yaml`](../../agr-interop-io/openapi/resultados-v1.yaml).

## Escenario

Otro sistema de la universidad, por ejemplo el de información académica o el portal de bienestar, necesita publicar
los resultados de las elecciones estudiantiles. Hoy solo podría hacerlo leyendo la web de AGORA o llamando a su API
interna. Esa API está hecha para la web: su forma cambia entre prototipos, no tiene un contrato publicado, usa el JWT
de un votante y no ofrece un formato que una hoja de cálculo pueda abrir.

IO1 agrega un **adaptador** (`agr-interop-io`) que traduce el modelo interno de AGORA a un **contrato estándar y
versionado**:

| Decisión | Estándar |
|---|---|
| Contrato escrito a mano, publicado por el propio servidor | OpenAPI 3.1 (`/interop/v1/openapi.yaml`) |
| Datos en dos formatos, a elección del cliente | JSON y CSV (RFC 4180), con `Accept` o `?format=` |
| Fechas | RFC 3339 en UTC |
| Errores | `application/problem+json` (RFC 9457) |
| Autenticación | Llave por sistema externo en `X-Interop-Key` (OpenAPI `apiKey`); se puede revocar una sin afectar a las demás |
| Versión | En la ruta (`/interop/v1`) y en cada respuesta (`schema_version: "1.0"`) |

El adaptador entra por `agr-proxy-rp` (S1 y S2 siguen valiendo: TLS, encabezados de seguridad, una sola puerta) y lee
los datos del gateway, como la web: los servicios de lógica siguen sin exponerse. La API es de solo lectura y nunca
publica quién votó.

```text
Sistema externo --HTTPS /interop/v1--> agr-proxy-rp --F23--> agr-interop-io --F24--> agr-gateway-or --> election, results
                                       (TLS, límite 10/s)    (contrato, llave,         (CF4: circuit breaker)
                                                              JSON/CSV, RFC 9457)
```

## Cómo ejecutarlo

En el clúster (las llaves van en un Secret propio, que no se versiona):

```bash
bash p4/io1/crear-secret-interop.sh            # antes de kubectl apply -k k8s/
kubectl apply -k k8s/
KEY=$(kubectl -n agora get secret agr-interop-keys -o jsonpath='{.data.INTEROP_API_KEYS}' | base64 -d)
curl --cacert p3/s1/certs/localhost.crt --resolve localhost:443:<IP de un nodo> \
     -H "X-Interop-Key: $KEY" "https://localhost/interop/v1/elections/1/results?format=csv"
```

En Docker Compose la llave de desarrollo es `dev-interop-key-0123456789` (`INTEROP_API_KEYS` en `.env`):

```bash
curl -k -H "X-Interop-Key: dev-interop-key-0123456789" https://localhost/interop/v1/elections/1/results
```

## Verificación

```bash
pip install pyyaml jsonschema schemathesis
bash p4/io1/verificar-io1.sh 2>&1 | tee p4/io1/evidencia_io1.txt     # k3d local: BASE_URL=https://localhost:9443/interop/v1
```

1. **Un sistema externo que solo conoce el contrato** ([`sistema_externo.py`](sistema_externo.py)). Descarga el
   contrato del servidor, consulta todas las elecciones y sus resultados en JSON y CSV, y valida cada respuesta contra
   los esquemas. Comprueba también que el CSV y el JSON digan lo mismo, y que los errores sigan RFC 9457. Valida el
   certificado de S1.
2. **Schemathesis.** Genera cientos de peticiones a partir del contrato (valores límite, tipos inválidos, métodos no
   declarados, secuencias entre operaciones) y comprueba que cada respuesta cumpla el contrato y RFC 9110.
3. **AGORA falla.** Se apaga `agr-results-lo`. El sistema externo debe recibir `503` RFC 9457 con `Retry-After`, no
   un error genérico ni una espera larga, y todo debe recuperarse solo cuando el servicio vuelve.

## Resultados

Medido el 2026-12-11 en un clúster k3d de 3 nodos (k3s v1.31.5), con las 21 NetworkPolicies aplicadas y dos réplicas
de `agr-interop-io`. Detalle: [`evidencia_io1.txt`](evidencia_io1.txt).

| Prueba | Resultado |
|---|---|
| Sistema externo: contrato, 3 elecciones, resultados JSON y CSV, 5 casos de error | **17 de 17** comprobaciones |
| Schemathesis (fases *coverage*, *fuzzing* y *stateful*, todas las comprobaciones) | **304 de 304** casos sin fallas |
| Pruebas del adaptador (`pytest`, cada respuesta contra el contrato) | **29 de 29** |
| `agr-results-lo` apagado | 8 de 8 respuestas `503` RFC 9457 con `Retry-After`. Las 3 primeras tardan 0,4–3,6 s (reintentos de CF4); con el circuito abierto, ~0,1 s |
| `agr-results-lo` de vuelta | `200` a los 11 s, sin reiniciar nada más |

**Lo que encontró Schemathesis** (en la primera corrida, 378 casos, 4 fallas, ya corregidas):

| Falla | Causa | Corrección |
|---|---|---|
| `GET /elections/1217595668607292669952` respondía `503` | El id no cabe en un entero de PostgreSQL y el gateway fallaba | El adaptador responde `404` a ids mayores que 2 147 483 647; el contrato declara `maximum` |
| `TRACE` respondía la página HTML de Nginx, que dice "nginx" (en todo el sitio, no solo en `/interop/`) | Nginx rechaza `TRACE` antes de elegir una `location`, con su página por defecto | `error_page 405` a nivel de `server` en `agr-proxy-rp/nginx.conf`: JSON, encabezado `Allow` y los encabezados de seguridad. Refuerza S2 |

## Riesgos que quedan

- **Llaves estáticas.** Una llave filtrada sirve hasta que se revoca (se cambia el Secret y se reinicia el
  Deployment). OAuth 2.0 con credenciales de cliente evitaría compartir un secreto fijo.
- **El límite de 10 peticiones por segundo es por IP y por réplica del proxy**, igual que el de S4.
- **Solo lectura y solo resultados.** Si otro sistema necesitara, por ejemplo, el padrón de votantes, haría falta una
  operación nueva en el contrato (`/interop/v1`) y revisar el anonimato.
- **El contrato no es un estándar del sector electoral.** Es un contrato propio sobre estándares de la web (OpenAPI,
  CSV, RFC 9457). Un formato de resultados electorales como el NIST SP 1500-100 (Election Results Common Data Format)
  queda fuera del alcance.
