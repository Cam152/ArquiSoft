from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import TypeAdapter
from sqlalchemy.orm import Session

from .. import cache, services
from ..database import get_db
from ..models import ElectionStatus
from ..schemas import (
    CandidateCreate,
    CandidateOut,
    ElectionCreate,
    ElectionOut,
    ElectionSummary,
    ElectionUpdate,
)
from ..security import require_admin

router = APIRouter(prefix="/elections", tags=["elections"])


# ---------- Lectura (pública) ----------


_SUMMARIES = TypeAdapter(list[ElectionSummary])


def _json(body: bytes, state: str) -> Response:
    return Response(content=body, media_type="application/json", headers={"X-Cache": state})


def _cached(key: str, load) -> Response:
    """Cache-Aside: Redis primero; si no está, load() lee PostgreSQL y el resultado se guarda con TTL."""
    if not cache.enabled():
        return _json(load(), "BYPASS")
    try:
        body = cache.get(key)
    except cache.CacheUnavailable:
        return _json(load(), "BYPASS")
    if body is not None:
        return _json(body, "HIT")
    body = load()
    cache.put(key, body)
    return _json(body, "MISS")


@router.get("", response_model=list[ElectionSummary])
def list_elections(
    status_filter: ElectionStatus | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
):
    def load() -> bytes:
        result = [ElectionSummary.model_validate(e) for e in services.list_elections(db, status_filter)]
        # Devuelve la conexión al pool antes de serializar la respuesta. La serialización usa el mismo grupo de
        # hilos que las peticiones; si la conexión siguiera tomada, con carga alta los hilos esperan conexiones y
        # las conexiones esperan hilos (bloqueo hasta pool_timeout). Ver Lab 6.
        db.close()
        return _SUMMARIES.dump_json(result)

    status_value = status_filter.value if status_filter is not None else None
    return _cached(cache.list_key(status_value), load)


@router.get("/{election_id}", response_model=ElectionOut)
def get_election(election_id: int, db: Session = Depends(get_db)):
    """Detalle de una elección con sus candidatos.

    Lo usa el Vote Service para validar que la elección esté abierta (`is_open`)
    y que el candidato exista. Un 404 no se guarda en la caché.
    """

    def load() -> bytes:
        result = ElectionOut.model_validate(services.get_election(db, election_id))
        db.close()  # misma razón que en list_elections
        return result.model_dump_json().encode()

    return _cached(cache.detail_key(election_id), load)


@router.get("/{election_id}/candidates/{candidate_id}", response_model=CandidateOut)
def get_candidate(election_id: int, candidate_id: int, db: Session = Depends(get_db)):
    return services.get_candidate(db, election_id, candidate_id)


# ---------- Escritura (requiere X-API-Key) ----------


@router.post(
    "",
    response_model=ElectionOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_admin)],
)
def create_election(data: ElectionCreate, db: Session = Depends(get_db)):
    election = services.create_election(db, data)
    cache.invalidate(election.id)
    return election


@router.patch(
    "/{election_id}",
    response_model=ElectionOut,
    dependencies=[Depends(require_admin)],
)
def update_election(election_id: int, data: ElectionUpdate, db: Session = Depends(get_db)):
    election = services.update_election(db, election_id, data)
    cache.invalidate(election_id)
    return election


@router.delete(
    "/{election_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_admin)],
)
def delete_election(election_id: int, db: Session = Depends(get_db)):
    services.delete_election(db, election_id)
    cache.invalidate(election_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{election_id}/candidates",
    response_model=CandidateOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_admin)],
)
def add_candidate(election_id: int, data: CandidateCreate, db: Session = Depends(get_db)):
    candidate = services.add_candidate(db, election_id, data)
    cache.invalidate(election_id)
    return candidate


@router.delete(
    "/{election_id}/candidates/{candidate_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_admin)],
)
def remove_candidate(election_id: int, candidate_id: int, db: Session = Depends(get_db)):
    services.remove_candidate(db, election_id, candidate_id)
    cache.invalidate(election_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{election_id}/activate",
    response_model=ElectionOut,
    dependencies=[Depends(require_admin)],
)
def activate_election(election_id: int, db: Session = Depends(get_db)):
    """Abre la elección (borrador -> activa). Requiere al menos 2 candidatos."""
    election = services.activate_election(db, election_id)
    cache.invalidate(election_id)
    return election


@router.post(
    "/{election_id}/close",
    response_model=ElectionOut,
    dependencies=[Depends(require_admin)],
)
def close_election(election_id: int, db: Session = Depends(get_db)):
    """Cierra la elección (activa -> cerrada)."""
    election = services.close_election(db, election_id)
    cache.invalidate(election_id)
    return election
