"""agr-interop-io · Adaptador de interoperabilidad de AGORA (IO1, Prototipo 4).

Expone a sistemas externos las elecciones y sus resultados con un contrato estándar (OpenAPI 3.1, JSON o CSV, errores
RFC 9457), independiente del modelo interno. Entra por agr-proxy-rp (/interop/v1/...) y obtiene los datos del gateway.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import formats
from .config import Settings, load_settings
from .gateway import ElectionNotFound, Gateway, GatewayError, HttpGateway

log = logging.getLogger("agr-interop-io")
PREFIX = "/interop/v1"
# Los identificadores de AGORA son enteros de PostgreSQL (integer): uno mayor no existe.
MAX_ID = 2_147_483_647
CONTRACT = Path(__file__).resolve().parent.parent / "openapi" / "resultados-v1.yaml"
NO_STORE = {"Cache-Control": "no-store"}
JSON_TYPE = "application/json"
CSV_TYPE = "text/csv"


class Problem(Exception):
    """Error con la forma de RFC 9457 (application/problem+json)."""

    def __init__(self, status: int, slug: str, title: str, detail: str, headers: dict[str, str] | None = None):
        super().__init__(detail)
        self.status, self.slug, self.title, self.detail, self.headers = status, slug, title, detail, headers or {}


def problem_response(request: Request, p: Problem) -> JSONResponse:
    body = {
        "type": f"urn:agora:interop:{p.slug}",
        "title": p.title,
        "status": p.status,
        "detail": p.detail,
        "instance": request.url.path,
    }
    return JSONResponse(body, status_code=p.status, media_type="application/problem+json", headers=p.headers)


def client_id(key: str) -> str:
    """Identificador del sistema externo para los logs, sin escribir la llave."""
    return hashlib.sha256(key.encode()).hexdigest()[:8]


def parse_accept(accept: str | None) -> list[tuple[str, float]]:
    if not accept or not accept.strip():
        return [("*/*", 1.0)]
    out = []
    for part in accept.split(","):
        pieces = [p.strip() for p in part.split(";")]
        media = pieces[0].lower()
        if not media:
            continue
        q = 1.0
        for param in pieces[1:]:
            if param.lower().startswith("q="):
                try:
                    q = float(param[2:])
                except ValueError:
                    q = 0.0
        out.append((media, q))
    return out


def negotiate(fmt: str | None, accept: str | None, allowed: tuple[str, ...]) -> str:
    """Elige "json" o "csv". `format` manda sobre `Accept`; JSON en empate o sin preferencia."""
    if fmt is not None:
        fmt = fmt.lower()
        if fmt not in allowed:
            raise Problem(400, "formato-invalido", "Formato inválido",
                          f"format debe ser uno de: {', '.join(allowed)}")
        return fmt
    media_of = {"json": JSON_TYPE, "csv": CSV_TYPE}
    best, best_q = None, 0.0
    for name in allowed:
        media = media_of[name]
        family = media.split("/")[0] + "/*"
        q = 0.0
        specificity = -1
        for m, mq in parse_accept(accept):
            level = 2 if m == media else 1 if m == family else 0 if m == "*/*" else -1
            if level > specificity:
                specificity, q = level, mq
        if q > best_q:
            best, best_q = name, q
    if best is None:
        raise Problem(406, "formato-no-aceptable", "Formato no aceptable",
                      "Accept no admite ninguno de estos formatos: " + ", ".join(media_of[a] for a in allowed))
    return best


def to_id(raw: str) -> int:
    if not raw.isdigit() or not 0 < int(raw) <= MAX_ID:
        raise Problem(404, "eleccion-no-encontrada", "Elección no encontrada", "La elección no existe")
    return int(raw)


def create_app(settings: Settings | None = None, gateway: Gateway | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.settings = settings or load_settings()
        own = gateway is None
        app.state.gateway = gateway or HttpGateway(app.state.settings.gateway_url, app.state.settings.timeout_s)
        app.state.contract = CONTRACT.read_bytes()
        yield
        if own:
            await app.state.gateway.close()

    # Sin /docs ni /openapi.json automáticos: el único contrato es el escrito a mano (openapi/resultados-v1.yaml).
    app = FastAPI(title="agr-interop-io", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

    @app.exception_handler(Problem)
    async def on_problem(request: Request, exc: Problem):
        return problem_response(request, exc)

    @app.exception_handler(StarletteHTTPException)
    async def on_http(request: Request, exc: StarletteHTTPException):
        if exc.status_code == 405:
            p = Problem(405, "metodo-no-permitido", "Método no permitido", "La API es de solo lectura (GET)",
                        {"Allow": "GET"})
        else:
            p = Problem(exc.status_code, "no-encontrado", "Recurso no encontrado", "El recurso no existe")
        return problem_response(request, p)

    @app.exception_handler(RequestValidationError)
    async def on_validation(request: Request, exc: RequestValidationError):
        return problem_response(request, Problem(400, "peticion-invalida", "Petición inválida", "Parámetros inválidos"))

    @app.exception_handler(GatewayError)
    async def on_gateway(request: Request, exc: GatewayError):
        log.warning("gateway no disponible: %s", exc.detail)
        return problem_response(request, Problem(
            503, "agora-no-disponible", "AGORA no disponible",
            "AGORA no puede responder en este momento. Intente de nuevo más tarde.",
            {"Retry-After": str(exc.retry_after or 5)},
        ))

    @app.middleware("http")
    async def authenticate(request: Request, call_next):
        path = request.url.path
        public = path == "/health" or path == f"{PREFIX}/openapi.yaml" or not path.startswith(PREFIX)
        cid = "-"
        if not public:
            key = request.headers.get("x-interop-key", "")
            ok = any(hmac.compare_digest(key.encode(), k.encode()) for k in request.app.state.settings.api_keys)
            if not ok:
                log.info("rechazada %s %s sin llave válida", request.method, path)
                return problem_response(request, Problem(
                    401, "llave-invalida", "Llave inválida", "Falta X-Interop-Key o no es válida",
                    {"WWW-Authenticate": 'ApiKey header="X-Interop-Key"'},
                ))
            cid = client_id(key)
        response = await call_next(request)
        if not public:
            log.info("cliente=%s %s %s -> %s", cid, request.method, path, response.status_code)
        return response

    def render(data: dict[str, Any], fmt: str, csv_text: str | None = None, filename: str | None = None) -> Response:
        if fmt == "csv":
            headers = dict(NO_STORE)
            if filename:
                headers["Content-Disposition"] = f'attachment; filename="{filename}"'
            return Response(csv_text or "", media_type="text/csv; charset=utf-8; header=present", headers=headers)
        return JSONResponse(data, headers=NO_STORE)

    @app.get("/health")
    async def health():
        return {"status": "ok", "service": "agr-interop-io"}

    @app.get(f"{PREFIX}/openapi.yaml")
    async def contract(request: Request):
        return Response(request.app.state.contract, media_type="application/yaml")

    @app.get(f"{PREFIX}/elections")
    async def list_elections(request: Request, format: str | None = None):
        fmt = negotiate(format, request.headers.get("accept"), ("json", "csv"))
        data = formats.election_list(await request.app.state.gateway.list_elections(), formats.now_rfc3339())
        return render(data, fmt, formats.election_list_csv(data) if fmt == "csv" else None, "agora-elecciones.csv")

    @app.get(f"{PREFIX}/elections/{{election_id}}")
    async def get_election(request: Request, election_id: str):
        negotiate(None, request.headers.get("accept"), ("json",))
        eid = to_id(election_id)
        try:
            election = await request.app.state.gateway.get_election(eid)
        except ElectionNotFound:
            raise Problem(404, "eleccion-no-encontrada", "Elección no encontrada", "La elección no existe")
        return render(formats.election_detail(election), "json")

    @app.get(f"{PREFIX}/elections/{{election_id}}/results")
    async def get_results(request: Request, election_id: str, format: str | None = None):
        fmt = negotiate(format, request.headers.get("accept"), ("json", "csv"))
        eid = to_id(election_id)
        gw = request.app.state.gateway
        try:
            # La elección primero: si no existe, 404 aunque resultados no responda.
            election = await gw.get_election(eid)
            results = await gw.get_results(eid)
        except ElectionNotFound:
            raise Problem(404, "eleccion-no-encontrada", "Elección no encontrada", "La elección no existe")
        data = formats.election_results(election, results, formats.now_rfc3339())
        csv_text = formats.election_results_csv(data) if fmt == "csv" else None
        return render(data, fmt, csv_text, f"agora-resultados-{eid}.csv")

    return app


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
app = create_app()
