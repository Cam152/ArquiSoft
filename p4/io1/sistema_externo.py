"""IO1 · Un sistema externo consume la API de resultados de AGORA usando SOLO su contrato (Camilo, P4).

Representa, por ejemplo, el sistema de información académica de la universidad, que publica los resultados de las
elecciones estudiantiles en su propio portal. No conoce el código de AGORA: descarga el contrato OpenAPI del servidor
(/interop/v1/openapi.yaml), consulta las elecciones y sus resultados en JSON y CSV, y valida cada respuesta contra los
esquemas del contrato. Termina con código 1 si alguna respuesta no cumple.

Uso (desde la raíz del repo; requiere PyYAML y jsonschema):
  INTEROP_KEY=<llave> python p4/io1/sistema_externo.py
Variables: BASE_URL (https://localhost/interop/v1), INTEROP_KEY, CA (p3/s1/certs/localhost.crt), SALIDA (carpeta donde
guardar los CSV descargados; por defecto no se guardan).
Llave en el clúster: kubectl -n agora get secret agr-interop-keys -o jsonpath='{.data.INTEROP_API_KEYS}' | base64 -d
"""

from __future__ import annotations

import csv
import io
import json
import os
import ssl
import sys
import urllib.error
import urllib.request
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[2]
BASE = os.environ.get("BASE_URL", "https://localhost/interop/v1").rstrip("/")
KEY = os.environ.get("INTEROP_KEY", "")
CA = os.environ.get("CA", str(ROOT / "p3" / "s1" / "certs" / "localhost.crt"))
OUT = os.environ.get("SALIDA")
CTX = ssl.create_default_context(cafile=CA)  # el certificado se valida: sin verify=False

fails = 0


def check(cid: str, name: str, ok: bool, detail: str = "") -> None:
    global fails
    fails += 0 if ok else 1
    print(f"  {'OK   ' if ok else 'FALLA'}  {cid:<4} {name:<58} {detail}")


def get(path: str, key: str | None = KEY, accept: str | None = None):
    req = urllib.request.Request(BASE + path)
    if key is not None:
        req.add_header("X-Interop-Key", key)
    if accept:
        req.add_header("Accept", accept)
    try:
        with urllib.request.urlopen(req, context=CTX, timeout=10) as res:
            return res.status, {k.lower(): v for k, v in res.headers.items()}, res.read()
    except urllib.error.HTTPError as err:
        return err.code, {k.lower(): v for k, v in err.headers.items()}, err.read()


def main() -> int:
    print(f"Sistema externo -> {BASE}")
    if not KEY:
        print("Falta INTEROP_KEY (la llave que AGORA entregó a este sistema).")
        return 2

    # 1. Contrato publicado por el servidor (sin llave)
    status, headers, body = get("/openapi.yaml", key=None)
    spec = yaml.safe_load(body) if status == 200 else {}
    check("C1", "Contrato OpenAPI publicado por AGORA", status == 200 and spec.get("openapi") == "3.1.0",
          f"HTTP {status}, OpenAPI {spec.get('openapi')} · {spec.get('info', {}).get('title', '')} v{spec.get('info', {}).get('version', '')}")
    components = spec.get("components", {})

    def validator(name: str) -> Draft202012Validator:
        return Draft202012Validator({"$ref": f"#/components/schemas/{name}", "components": components},
                                    format_checker=FormatChecker())

    def conforms(name: str, data) -> tuple[bool, str]:
        errors = [e.message for e in validator(name).iter_errors(data)]
        return not errors, ("cumple " + name) if not errors else "; ".join(errors[:2])

    # 2. Lista de elecciones
    status, headers, body = get("/elections")
    data = json.loads(body) if status == 200 else {}
    ok, why = conforms("ElectionList", data)
    elections = data.get("elections", [])
    check("C2", "GET /elections (JSON)", status == 200 and ok, f"HTTP {status}, {len(elections)} elecciones, {why}")
    check("C3", "Cache-Control: no-store", headers.get("cache-control") == "no-store", headers.get("cache-control", ""))

    # 3. Cada elección y sus resultados
    print()
    for e in elections:
        eid = e["election_id"]
        status, _, body = get(f"/elections/{eid}")
        detail = json.loads(body)
        ok, why = conforms("Election", detail)
        check("C4", f"GET /elections/{eid}", status == 200 and ok, f"{len(detail.get('candidates', []))} candidatos, {why}")

        status, _, body = get(f"/elections/{eid}/results")
        res = json.loads(body)
        ok, why = conforms("ElectionResults", res)
        total = sum(c["votes"] for c in res.get("candidates", []))
        consistent = ok and total == res["total_votes"] and len(res["candidates"]) == len(detail.get("candidates", []))
        check("C5", f"GET /elections/{eid}/results (JSON)", status == 200 and consistent,
              f"{e['status']}, final={res.get('election', {}).get('is_final')}, {res.get('total_votes')} votos, {why}")

        status, headers, body = get(f"/elections/{eid}/results", accept="text/csv")
        text = body.decode("utf-8")
        rows = list(csv.DictReader(io.StringIO(text)))
        csv_votes = sum(int(r["votes"]) for r in rows)
        check("C6", f"GET /elections/{eid}/results (CSV, Accept: text/csv)",
              status == 200 and headers.get("content-type", "").startswith("text/csv") and text.endswith("\r\n")
              and csv_votes == res.get("total_votes") and len(rows) == len(res.get("candidates", [])),
              f"{len(rows)} filas, {csv_votes} votos, igual al JSON")
        if OUT:
            Path(OUT).mkdir(parents=True, exist_ok=True)
            (Path(OUT) / f"agora-resultados-{eid}.csv").write_text(text, encoding="utf-8", newline="")
        if res.get("candidates"):
            print("         " + " · ".join(f"{c['position']}. {c['name']} {c['votes']} ({c['percentage']:.2f} %)"
                                         for c in res["candidates"]))

    # 4. Errores en formato RFC 9457
    print()
    cases = [
        ("E1", "Sin llave -> 401", "/elections/1/results", None, None, 401),
        ("E2", "Llave revocada o falsa -> 401", "/elections/1/results", "llave-que-no-existe-0000", None, 401),
        ("E3", "Elección inexistente -> 404", "/elections/999999/results", KEY, None, 404),
        ("E4", "Formato no soportado (Accept: application/xml) -> 406", "/elections/1/results", KEY, "application/xml", 406),
        ("E5", "Parámetro inválido (?format=xml) -> 400", "/elections/1/results?format=xml", KEY, None, 400),
    ]
    for cid, name, path, key, accept, expected in cases:
        status, headers, body = get(path, key=key, accept=accept)
        try:
            ok, why = conforms("Problem", json.loads(body))
        except ValueError:
            ok, why = False, "no es JSON"
        ctype = headers.get("content-type", "")
        check(cid, name, status == expected and ok and ctype.startswith("application/problem+json"),
              f"HTTP {status}, {ctype}, {why}")

    print(f"\nFallas: {fails}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
