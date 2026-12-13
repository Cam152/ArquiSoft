# agr-interop-io · Adaptador de interoperabilidad (IO1)

Responsable: Camilo. Python 3.12 y FastAPI, puerto **8006**. Escenario y evidencia: [`p4/io1/`](../p4/io1/README.md).

Expone a sistemas externos las elecciones de AGORA y sus resultados con un contrato estable, independiente del modelo
interno. Es un **Adapter**: el resto de AGORA no cambia, y el único lugar donde el modelo interno se une con el
formato externo es [`app/formats.py`](app/formats.py).

| Método y ruta (por el proxy: `https://<host>/interop/v1/...`) | Qué hace |
|---|---|
| `GET /openapi.yaml` | El contrato (OpenAPI 3.1). Sin llave |
| `GET /elections` | Elecciones, en JSON o CSV |
| `GET /elections/{id}` | Una elección con sus candidatos, en orden del tarjetón |
| `GET /elections/{id}/results` | Resultados por candidato (votos, porcentaje, puesto), en JSON o CSV |

- **Contrato primero.** [`openapi/resultados-v1.yaml`](openapi/resultados-v1.yaml) se escribe a mano y es la fuente
  de verdad. El servicio lo sirve tal cual y no publica el `/docs` automático de FastAPI. Las pruebas validan cada
  respuesta contra sus esquemas, así que el código no puede separarse del contrato sin que falle CI.
- **Formatos.** JSON por defecto; CSV (RFC 4180, UTF-8, CRLF) con `Accept: text/csv` o `?format=csv`.
- **Errores** en `application/problem+json` (RFC 9457). Si el gateway no responde o tiene el circuito abierto (CF4),
  devuelve `503` con `Retry-After`.
- **Llaves** en `X-Interop-Key`, una por sistema externo (`INTEROP_API_KEYS`, separadas por comas, mínimo 16
  caracteres). Sin llaves el servicio no arranca. Los logs registran un identificador de la llave, nunca la llave.
- **Datos.** Solo lee del gateway (`GET /elections`, `/elections/{id}`, `/results/{id}`), como la web. No conoce a los
  servicios de lógica ni a las bases, y no guarda estado: corre con 2 réplicas (CF1, Hot Spare).

## Variables de entorno

| Variable | Por defecto | Para qué |
|---|---|---|
| `INTEROP_API_KEYS` | (obligatoria) | Llaves de los sistemas externos |
| `GATEWAY_URL` | `http://agr-gateway-or:8080` | Gateway de AGORA |
| `UPSTREAM_TIMEOUT_S` | `5` | Tiempo máximo de cada llamada al gateway |

## Pruebas

```bash
cd agr-interop-io
pip install -r requirements-dev.txt
pytest          # 29 pruebas: contrato OpenAPI válido y cada respuesta contra sus esquemas
```

En Windows sin Python 3.12, dentro de Docker:
`docker run --rm -v "${PWD}:/src:ro" python:3.12-slim sh -c "cp -r /src /tmp/a && cd /tmp/a && pip install -q -r requirements-dev.txt && pytest -q"`
