"""R2 · Cache-Aside en agr-election-lo (app/cache.py), con Redis simulado (fakeredis)."""

import fakeredis
import pytest

from app import cache
from app.config import settings
from tests.test_api import ADMIN, add_candidate, create_election


@pytest.fixture()
def redis_on(monkeypatch):
    fake = fakeredis.FakeRedis()
    monkeypatch.setattr(cache, "_client", fake)
    monkeypatch.setattr(settings, "cache_enabled", True)
    return fake


class _Down:
    def __getattr__(self, name):
        def fail(*_a, **_k):
            raise ConnectionError("agr-cache-db no responde")

        return fail


def test_disabled_reads_postgres_and_says_bypass(client):
    create_election(client)
    r = client.get("/elections")
    assert r.status_code == 200
    assert r.headers["X-Cache"] == "BYPASS"
    assert len(r.json()) == 1


def test_miss_then_hit_with_same_body(client, redis_on):
    e = create_election(client)
    first = client.get("/elections")
    second = client.get("/elections")
    assert (first.headers["X-Cache"], second.headers["X-Cache"]) == ("MISS", "HIT")
    assert first.json() == second.json()
    d1, d2 = client.get(f"/elections/{e['id']}"), client.get(f"/elections/{e['id']}")
    assert (d1.headers["X-Cache"], d2.headers["X-Cache"]) == ("MISS", "HIT")
    assert d2.json()["id"] == e["id"]
    assert int(redis_on.get(cache.HITS)) == 2 and int(redis_on.get(cache.MISSES)) == 2


def test_entries_expire_with_short_ttl(client, redis_on):
    create_election(client)
    client.get("/elections")
    ttl = redis_on.ttl(cache.list_key(None))
    assert 0 < ttl <= settings.cache_ttl_seconds == 5


def test_status_filter_has_its_own_key(client, redis_on):
    create_election(client)
    assert client.get("/elections", params={"status": "draft"}).headers["X-Cache"] == "MISS"
    assert client.get("/elections").headers["X-Cache"] == "MISS"
    assert client.get("/elections", params={"status": "draft"}).headers["X-Cache"] == "HIT"


def test_writes_invalidate_list_and_detail(client, redis_on):
    e = create_election(client, name="Antes")
    eid = e["id"]
    client.get("/elections"), client.get(f"/elections/{eid}")

    assert client.patch(f"/elections/{eid}", json={"name": "Después"}, headers=ADMIN).status_code == 200
    r = client.get(f"/elections/{eid}")
    assert r.headers["X-Cache"] == "MISS" and r.json()["name"] == "Después"
    assert client.get("/elections").json()[0]["name"] == "Después"

    add_candidate(client, eid, "Ana")
    add_candidate(client, eid, "Luis")
    assert len(client.get(f"/elections/{eid}").json()["candidates"]) == 2

    client.get(f"/elections/{eid}")  # HIT
    assert client.post(f"/elections/{eid}/activate", headers=ADMIN).status_code == 200
    opened = client.get(f"/elections/{eid}")
    assert opened.headers["X-Cache"] == "MISS" and opened.json()["is_open"] is True

    assert client.post(f"/elections/{eid}/close", headers=ADMIN).status_code == 200
    assert client.get(f"/elections/{eid}").json()["status"] == "closed"


def test_create_invalidates_list(client, redis_on):
    create_election(client, name="Uno")
    assert len(client.get("/elections").json()) == 1
    create_election(client, name="Dos")
    r = client.get("/elections")
    assert r.headers["X-Cache"] == "MISS" and len(r.json()) == 2


def test_not_found_is_not_cached(client, redis_on):
    assert client.get("/elections/999").status_code == 404
    assert redis_on.get(cache.detail_key(999)) is None


def test_redis_down_fails_open(client, monkeypatch):
    monkeypatch.setattr(cache, "_client", _Down())
    monkeypatch.setattr(settings, "cache_enabled", True)
    e = create_election(client)  # la invalidación falla en silencio
    r = client.get(f"/elections/{e['id']}")
    assert r.status_code == 200 and r.headers["X-Cache"] == "BYPASS"
