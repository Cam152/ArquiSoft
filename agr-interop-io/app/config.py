"""Configuración de agr-interop-io (variables de entorno)."""

from __future__ import annotations

import os
from dataclasses import dataclass

MIN_KEY_LENGTH = 16


@dataclass(frozen=True)
class Settings:
    # El adaptador solo habla con el gateway, como la web y la CLI: los servicios de lógica no se exponen (S3).
    gateway_url: str
    # Una llave por sistema externo. Varias, separadas por comas, para poder revocar una sin afectar a las demás.
    api_keys: frozenset[str]
    timeout_s: float


def load_settings(env: dict[str, str] | None = None) -> Settings:
    env = dict(os.environ) if env is None else env
    keys = frozenset(k.strip() for k in env.get("INTEROP_API_KEYS", "").split(",") if k.strip())
    if not keys:
        raise RuntimeError("Falta INTEROP_API_KEYS: sin llaves ningún sistema externo podría entrar")
    short = [k for k in keys if len(k) < MIN_KEY_LENGTH]
    if short:
        raise RuntimeError(f"Cada llave de INTEROP_API_KEYS debe tener al menos {MIN_KEY_LENGTH} caracteres")
    return Settings(
        gateway_url=env.get("GATEWAY_URL", "http://agr-gateway-or:8080").rstrip("/"),
        api_keys=keys,
        timeout_s=float(env.get("UPSTREAM_TIMEOUT_S", "5")),
    )
