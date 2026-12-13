"""Pruebas de agr-interop-io. Cada respuesta se valida contra los esquemas del contrato (openapi/resultados-v1.yaml):
si el código y el contrato se separan, las pruebas fallan."""

from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml
from jsonschema import Draft202012Validator, FormatChecker
from openapi_spec_validator import validate as validate_spec

from app.config import Settings, load_settings
from app.gateway import ElectionNotFound, GatewayError, HttpGateway
from app.main import create_app, negotiate, Problem

CONTRACT = Path(__file__).resolve().parent.parent / "openapi" / "resultados-v1.yaml"
SPEC = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))
KEY = "llave-de-prueba-0123456789"
OTHER_KEY = "otra-llave-de-prueba-abcdef"


def schema(name: str) -> Draft202012Validator:
    root = {"$ref": f"#/components/schemas/{name}", "components": SPEC["components"]}
    return Draft202012Validator(root, format_checker=FormatChecker())


def assert_valid(name: str, body: Any) -> None:
    errors = list(schema(name).iter_errors(body))
    assert not errors, [e.message for e in errors]


ELECTION = {
    "id": 1,
    "name": "Representante estudiantil 2026",
    "description": "Consejo superior",
    "status": "active",
    "starts_at": "2026-12-14T13:00:00",
    "ends_at": None,
    "created_at": "2026-12-01T10:00:00",
    "is_open": True,
    "candidate_count": 3,
    "candidates": [
        {"id": 11, "election_id": 1, "number": 2, "name": "Ana Gómez", "description": None},
        {"id": 10, "election_id": 1, "number": 1, "name": "Luis Pérez", "description": "Lista A"},
        {"id": 12, "election_id": 1, "number": 3, "name": "Voto en blanco", "description": None},
    ],
}
RESULTS = {
    "election_id": 1,
    "election_name": "Representante estudiantil 2026",
    "total_votes": 12,
    "results": [
        {"candidate_id": 11, "candidate_name": "Ana Gómez", "votes": 7, "percentage": 58.33},
        {"candidate_id": 10, "candidate_name": "Luis Pérez", "votes": 5, "percentage": 41.67},
        # El candidato 12 no tiene votos y el gateway podría no devolverlo; el 99 ya no existe.
        {"candidate_id": 99, "candidate_name": "Borrado", "votes": 3, "percentage": 0},
    ],
}


class FakeGateway:
    def __init__(self) -> None:
        self.elections = {1: ELECTION, 2: {**ELECTION, "id": 2, "status": "closed", "is_open": False,
                                            "name": "Consejo, \"facultad\"", "candidates": []}}
        self.fail: GatewayError | None = None
        self.calls: list[str] = []

    async def list_elections(self):
        self.calls.append("list")
        if self.fail:
            raise self.fail
        return [{k: v for k, v in e.items() if k != "candidates"} for e in self.elections.values()]

    async def get_election(self, election_id):
        self.calls.append(f"election:{election_id}")
        if self.fail:
            raise self.fail
        if election_id not in self.elections:
            raise ElectionNotFound()
        return self.elections[election_id]

    async def get_results(self, election_id):
        self.calls.append(f"results:{election_id}")
        if self.fail:
            raise self.fail
        return RESULTS if election_id == 1 else {"election_id": 2, "total_votes": 0, "results": []}


@pytest.fixture
def gw() -> FakeGateway:
    return FakeGateway()


@pytest.fixture
async def client(gw):
    settings = Settings(gateway_url="http://gw", api_keys=frozenset({KEY, OTHER_KEY}), timeout_s=1)
    app = create_app(settings, gw)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            yield c


H = {"X-Interop-Key": KEY}


# ---- Contrato --------------------------------------------------------------------------------------------------


def test_el_contrato_es_openapi_31_valido():
    validate_spec(SPEC)
    assert SPEC["openapi"] == "3.1.0"


async def test_sirve_el_contrato_sin_llave(client):
    r = await client.get("/interop/v1/openapi.yaml")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/yaml")
    assert yaml.safe_load(r.text)["info"]["title"] == SPEC["info"]["title"]


async def test_no_publica_la_documentacion_automatica_de_fastapi(client):
    for path in ("/docs", "/openapi.json", "/redoc"):
        assert (await client.get(path)).status_code == 404


# ---- Autenticación ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize("headers", [{}, {"X-Interop-Key": "mala"}, {"X-Interop-Key": KEY + "x"}])
async def test_sin_llave_valida_responde_401_problem(client, gw, headers):
    r = await client.get("/interop/v1/elections/1/results", headers=headers)
    assert r.status_code == 401
    assert r.headers["content-type"] == "application/problem+json"
    assert "X-Interop-Key" in r.headers["www-authenticate"]
    assert_valid("Problem", r.json())
    assert gw.calls == []  # no llega al gateway


async def test_cada_sistema_externo_tiene_su_llave(client):
    assert (await client.get("/interop/v1/elections", headers={"X-Interop-Key": OTHER_KEY})).status_code == 200


def test_configuracion_exige_llaves_largas():
    with pytest.raises(RuntimeError):
        load_settings({})
    with pytest.raises(RuntimeError):
        load_settings({"INTEROP_API_KEYS": "corta"})
    s = load_settings({"INTEROP_API_KEYS": f" {KEY} , {OTHER_KEY} ", "GATEWAY_URL": "http://gw:8080/"})
    assert s.api_keys == {KEY, OTHER_KEY} and s.gateway_url == "http://gw:8080"


# ---- Elecciones ------------------------------------------------------------------------------------------------


async def test_lista_de_elecciones_cumple_el_contrato(client):
    r = await client.get("/interop/v1/elections", headers=H)
    assert r.status_code == 200
    assert r.headers["cache-control"] == "no-store"
    body = r.json()
    assert_valid("ElectionList", body)
    first = body["elections"][0]
    assert first["starts_at"] == "2026-12-14T13:00:00Z"  # sin zona en AGORA -> UTC con Z
    assert first["is_final"] is False
    assert body["elections"][1]["is_final"] is True


async def test_eleccion_con_candidatos_en_orden_del_tarjeton(client):
    r = await client.get("/interop/v1/elections/1", headers=H)
    assert r.status_code == 200
    body = r.json()
    assert_valid("Election", body)
    assert [c["number"] for c in body["candidates"]] == [1, 2, 3]
    assert "created_at" not in body and "is_open" not in body  # el modelo interno no se filtra


@pytest.mark.parametrize("raw", ["999", "0", "-1", "abc", "2147483648", "1217595668607292669952"])
async def test_eleccion_inexistente_404_problem(client, raw):
    r = await client.get(f"/interop/v1/elections/{raw}/results", headers=H)
    assert r.status_code == 404
    assert r.headers["content-type"] == "application/problem+json"
    assert_valid("Problem", r.json())


# ---- Resultados ------------------------------------------------------------------------------------------------


async def test_resultados_json_cumplen_el_contrato(client):
    r = await client.get("/interop/v1/elections/1/results", headers=H)
    assert r.status_code == 200
    body = r.json()
    assert_valid("ElectionResults", body)
    assert body["total_votes"] == 12  # el conteo del candidato que ya no existe no se publica
    assert [(c["position"], c["name"], c["votes"], c["percentage"]) for c in body["candidates"]] == [
        (1, "Ana Gómez", 7, 58.33),
        (2, "Luis Pérez", 5, 41.67),
        (3, "Voto en blanco", 0, 0.0),
    ]


async def test_resultados_sin_votos(client):
    r = await client.get("/interop/v1/elections/2/results", headers=H)
    body = r.json()
    assert_valid("ElectionResults", body)
    assert body["total_votes"] == 0 and body["election"]["is_final"] is True


@pytest.mark.parametrize("query,accept", [("?format=csv", None), ("", "text/csv"), ("?format=csv", "application/json")])
async def test_resultados_csv_rfc4180(client, query, accept):
    headers = dict(H)
    if accept:
        headers["Accept"] = accept
    r = await client.get(f"/interop/v1/elections/1/results{query}", headers=headers)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert "header=present" in r.headers["content-type"]
    assert 'filename="agora-resultados-1.csv"' in r.headers["content-disposition"]
    assert r.text.count("\r\n") == 4  # encabezado + 3 candidatos, CRLF
    rows = list(csv.DictReader(io.StringIO(r.text)))
    assert [(x["position"], x["name"], x["votes"], x["percentage"]) for x in rows] == [
        ("1", "Ana Gómez", "7", "58.33"), ("2", "Luis Pérez", "5", "41.67"), ("3", "Voto en blanco", "0", "0.00"),
    ]
    assert rows[0]["is_final"] == "false"


async def test_csv_escapa_comas_y_comillas(client):
    r = await client.get("/interop/v1/elections?format=csv", headers=H)
    rows = list(csv.DictReader(io.StringIO(r.text)))
    assert rows[1]["name"] == 'Consejo, "facultad"'
    assert '"Consejo, ""facultad"""' in r.text


async def test_formato_desconocido_400(client):
    r = await client.get("/interop/v1/elections/1/results?format=xml", headers=H)
    assert r.status_code == 400
    assert_valid("Problem", r.json())


async def test_accept_sin_formato_soportado_406(client):
    r = await client.get("/interop/v1/elections/1/results", headers={**H, "Accept": "application/xml"})
    assert r.status_code == 406
    assert_valid("Problem", r.json())


def test_negociacion_de_formato():
    assert negotiate(None, None, ("json", "csv")) == "json"
    assert negotiate(None, "*/*", ("json", "csv")) == "json"
    assert negotiate(None, "text/csv;q=0.9, application/json;q=0.5", ("json", "csv")) == "csv"
    assert negotiate(None, "text/*", ("json", "csv")) == "csv"
    assert negotiate(None, "application/json, text/csv", ("json", "csv")) == "json"
    with pytest.raises(Problem):
        negotiate(None, "application/json;q=0", ("json",))


# ---- Fallas de AGORA (CF4) -------------------------------------------------------------------------------------


async def test_gateway_no_disponible_503_con_retry_after(client, gw):
    gw.fail = GatewayError("circuito abierto", retry_after=7)
    r = await client.get("/interop/v1/elections/1/results", headers=H)
    assert r.status_code == 503
    assert r.headers["retry-after"] == "7"
    assert_valid("Problem", r.json())


async def test_solo_lectura(client):
    r = await client.post("/interop/v1/elections", headers=H)
    assert r.status_code == 405
    assert r.headers["allow"] == "GET"


# ---- Cliente HTTP del gateway ----------------------------------------------------------------------------------


async def test_cliente_traduce_respuestas_del_gateway():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/elections/1":
            return httpx.Response(200, json=ELECTION)
        if request.url.path == "/results/1":
            return httpx.Response(503, headers={"Retry-After": "10"}, json={"detail": "circuito abierto"})
        return httpx.Response(404, json={"detail": "no"})

    gw = HttpGateway("http://gw", 1, transport=httpx.MockTransport(handler))
    assert (await gw.get_election(1))["id"] == 1
    with pytest.raises(GatewayError) as err:
        await gw.get_results(1)
    assert err.value.retry_after == 10
    with pytest.raises(ElectionNotFound):
        await gw.get_election(2)
    await gw.close()


async def test_cliente_gateway_caido():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("sin ruta", request=request)

    gw = HttpGateway("http://gw", 1, transport=httpx.MockTransport(handler))
    with pytest.raises(GatewayError):
        await gw.list_elections()
    await gw.close()
