"""R2 · Cache-Aside (PLAN_P4 §1): Redis agr-cache-db delante de PostgreSQL para las lecturas de elecciones.

Lectura: se busca la respuesta ya serializada en Redis; si está (HIT) se devuelve sin tocar la base; si no (MISS) se
consulta PostgreSQL, se guarda con un TTL corto (CACHE_TTL_SECONDS, 5 s) y se devuelve. Escritura: cualquier cambio
de una elección (crear, editar, borrar, candidatos, abrir o cerrar) borra la lista y el detalle afectados, así que
la siguiente lectura ya ve el dato nuevo; el TTL acota lo que puede quedar viejo si una invalidación se pierde.

- CACHE_ENABLED (false por defecto) enciende o apaga la caché sin reconstruir la imagen: es la variable que compara la
  prueba R2 (kubectl set env deploy/agr-election-lo CACHE_ENABLED=true|false).
- Cada respuesta lleva X-Cache: HIT, MISS o BYPASS (caché apagada o Redis caído) como evidencia.
- Contadores agora:cache:hits y agora:cache:misses en Redis, para la tasa de HIT de la prueba.
- Falla abierta: si Redis no responde en CACHE_TIMEOUT_SECONDS, se lee de PostgreSQL y se responde igual (BYPASS).
  La caché nunca es la razón de un error: la fuente de verdad sigue siendo agr-elections-db.
"""

import logging

from .config import settings

log = logging.getLogger("agr-election-lo.cache")

PREFIX = "agora:elections:"
LIST_VARIANTS = ("all", "draft", "active", "closed")
HITS, MISSES = "agora:cache:hits", "agora:cache:misses"

_client = None


def _redis():
    global _client
    if _client is None:
        import redis

        _client = redis.Redis.from_url(
            settings.cache_url,
            socket_timeout=settings.cache_timeout_seconds,
            socket_connect_timeout=settings.cache_timeout_seconds,
        )
    return _client


def enabled() -> bool:
    return settings.cache_enabled


def list_key(status: str | None) -> str:
    return f"{PREFIX}list:{status or 'all'}"


def detail_key(election_id: int) -> str:
    return f"{PREFIX}detail:{election_id}"


def get(key: str) -> bytes | None:
    """Devuelve la respuesta guardada o None. Lanza CacheUnavailable si Redis no responde."""
    try:
        r = _redis()
        value = r.get(key)
        r.incr(HITS if value is not None else MISSES)
        return value
    except Exception as exc:  # redis.RedisError, timeouts, DNS
        log.warning("caché no disponible al leer %s: %s", key, exc)
        raise CacheUnavailable() from exc


def put(key: str, body: bytes) -> None:
    try:
        _redis().set(key, body, ex=settings.cache_ttl_seconds)
    except Exception as exc:
        log.warning("caché no disponible al guardar %s: %s", key, exc)


def invalidate(election_id: int | None = None) -> None:
    """Borra todas las variantes de la lista y, si se da, el detalle de la elección."""
    if not enabled():
        return
    keys = [list_key(None if v == "all" else v) for v in LIST_VARIANTS]
    if election_id is not None:
        keys.append(detail_key(election_id))
    try:
        _redis().delete(*keys)
    except Exception as exc:
        # El TTL (5 s) acota cuánto puede quedar viejo el dato si la invalidación falla.
        log.warning("no se pudo invalidar la caché %s: %s", keys, exc)


class CacheUnavailable(Exception):
    """Redis no respondió; quien llama lee de PostgreSQL."""
