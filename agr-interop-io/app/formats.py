"""Traducción del modelo interno de AGORA al formato de intercambio (contrato openapi/resultados-v1.yaml).

El modelo interno no es un contrato público: puede cambiar entre prototipos. Este módulo es el único lugar donde se
une con el formato externo, que sí es estable (patrón Adapter).
"""

from __future__ import annotations

import csv
import io
from datetime import datetime, timezone
from typing import Any

SCHEMA_VERSION = "1.0"
SOURCE = "AGORA"
STATUSES = {"draft", "active", "closed"}


def rfc3339(value: Any) -> str | None:
    """Fecha de AGORA (ISO 8601, a veces sin zona) a RFC 3339 en UTC con sufijo Z."""
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        text = str(value).strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        # agr-election-lo guarda las fechas en UTC sin zona.
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def now_rfc3339() -> str:
    return rfc3339(datetime.now(timezone.utc)) or ""


def _status(raw: Any) -> str:
    status = str(raw or "").lower()
    if status not in STATUSES:
        raise ValueError(f"Estado de elección desconocido: {raw!r}")
    return status


def election_summary(e: dict[str, Any]) -> dict[str, Any]:
    status = _status(e.get("status"))
    candidates = e.get("candidates")
    count = e.get("candidate_count")
    if count is None:
        count = len(candidates) if isinstance(candidates, list) else 0
    return {
        "election_id": int(e["id"]),
        "name": str(e["name"]),
        "description": e.get("description"),
        "status": status,
        "is_final": status == "closed",
        "starts_at": rfc3339(e.get("starts_at")),
        "ends_at": rfc3339(e.get("ends_at")),
        "candidate_count": int(count),
    }


def election_list(elections: list[dict[str, Any]], generated_at: str) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "source": SOURCE,
        "generated_at": generated_at,
        "elections": [election_summary(e) for e in elections],
    }


def election_detail(e: dict[str, Any]) -> dict[str, Any]:
    candidates = sorted(e.get("candidates") or [], key=lambda c: (int(c["number"]), int(c["id"])))
    return {
        "schema_version": SCHEMA_VERSION,
        "source": SOURCE,
        **election_summary(e),
        "candidates": [
            {
                "candidate_id": int(c["id"]),
                "number": int(c["number"]),
                "name": str(c["name"]),
                "description": c.get("description"),
            }
            for c in candidates
        ],
    }


def election_results(e: dict[str, Any], results: dict[str, Any], generated_at: str) -> dict[str, Any]:
    """Une la elección (candidatos, número, estado) con los conteos que compone el gateway.

    Se parte de los candidatos de la elección, así un candidato sin votos aparece con 0 aunque el gateway no lo
    devuelva, y un conteo de un candidato que ya no existe no se publica.
    """
    counts = {int(r["candidate_id"]): int(r.get("votes", 0)) for r in results.get("results", [])}
    rows = [
        {
            "candidate_id": int(c["id"]),
            "number": int(c["number"]),
            "name": str(c["name"]),
            "votes": max(0, counts.get(int(c["id"]), 0)),
        }
        for c in e.get("candidates") or []
    ]
    total = sum(r["votes"] for r in rows)
    rows.sort(key=lambda r: (-r["votes"], r["number"], r["candidate_id"]))
    candidates = []
    for position, r in enumerate(rows, start=1):
        pct = round(r["votes"] * 100 / total, 2) if total else 0.0
        candidates.append({"position": position, **r, "percentage": pct})
    return {
        "schema_version": SCHEMA_VERSION,
        "source": SOURCE,
        "generated_at": generated_at,
        "election": election_summary(e),
        "total_votes": total,
        "candidates": candidates,
    }


# ---- CSV (RFC 4180: comas, comillas dobles cuando hace falta, CRLF) ---------------------------------------------


def _csv(header: list[str], rows: list[list[Any]]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow(header)
    for row in rows:
        writer.writerow(["" if v is None else ("true" if v is True else "false" if v is False else v) for v in row])
    return buf.getvalue()


def election_list_csv(data: dict[str, Any]) -> str:
    header = ["election_id", "name", "status", "is_final", "starts_at", "ends_at", "candidate_count"]
    return _csv(header, [[e[h] for h in header] for e in data["elections"]])


def election_results_csv(data: dict[str, Any]) -> str:
    e = data["election"]
    header = [
        "election_id", "election_name", "status", "is_final", "generated_at",
        "position", "candidate_id", "number", "name", "votes", "percentage",
    ]
    rows = [
        [e["election_id"], e["name"], e["status"], e["is_final"], data["generated_at"],
         c["position"], c["candidate_id"], c["number"], c["name"], c["votes"], f'{c["percentage"]:.2f}']
        for c in data["candidates"]
    ]
    return _csv(header, rows)
