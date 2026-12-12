"""Cliente del gateway (agr-gateway-or): las mismas rutas públicas que usan la web y la CLI.

El adaptador no conoce a agr-election-lo ni a agr-results-lo; el gateway sigue siendo el único que los llama. Así
hereda el circuit breaker y los reintentos de CF4: si un servicio cae, el gateway responde 503 al instante y el
adaptador lo traduce a un 503 con Retry-After para el sistema externo.
"""

from __future__ import annotations

from typing import Any, Protocol

import httpx


class GatewayError(Exception):
    """El gateway no respondió o respondió algo que el adaptador no sabe usar."""

    def __init__(self, detail: str, retry_after: int | None = None) -> None:
        super().__init__(detail)
        self.detail = detail
        self.retry_after = retry_after


class ElectionNotFound(Exception):
    pass


class Gateway(Protocol):
    async def list_elections(self) -> list[dict[str, Any]]: ...

    async def get_election(self, election_id: int) -> dict[str, Any]: ...

    async def get_results(self, election_id: int) -> dict[str, Any]: ...


def _retry_after(res: httpx.Response) -> int | None:
    raw = res.headers.get("retry-after")
    if raw and raw.strip().isdigit():
        return max(1, int(raw.strip()))
    return None


class HttpGateway:
    def __init__(self, base_url: str, timeout_s: float, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._client = httpx.AsyncClient(base_url=base_url, timeout=timeout_s, transport=transport)

    async def close(self) -> None:
        await self._client.aclose()

    async def _get(self, path: str) -> Any:
        try:
            res = await self._client.get(path, headers={"Accept": "application/json"})
        except httpx.HTTPError as exc:
            raise GatewayError(f"El gateway no respondió ({type(exc).__name__})", retry_after=5) from exc
        if res.status_code == 404:
            raise ElectionNotFound(path)
        if res.status_code != 200:
            # 502/503 del gateway (CF4: circuito abierto) u otro error: el sistema externo debe reintentar más tarde.
            raise GatewayError(f"El gateway respondió {res.status_code}", retry_after=_retry_after(res) or 5)
        try:
            return res.json()
        except ValueError as exc:
            raise GatewayError("El gateway respondió algo que no es JSON") from exc

    async def list_elections(self) -> list[dict[str, Any]]:
        data = await self._get("/elections")
        if not isinstance(data, list):
            raise GatewayError("Lista de elecciones con forma inesperada")
        return data

    async def get_election(self, election_id: int) -> dict[str, Any]:
        data = await self._get(f"/elections/{election_id}")
        if not isinstance(data, dict) or not isinstance(data.get("candidates"), list):
            raise GatewayError("Elección con forma inesperada")
        return data

    async def get_results(self, election_id: int) -> dict[str, Any]:
        data = await self._get(f"/results/{election_id}")
        if not isinstance(data, dict) or not isinstance(data.get("results"), list):
            raise GatewayError("Resultados con forma inesperada")
        return data
