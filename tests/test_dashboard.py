import asyncio
from datetime import datetime, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.adapters.radar import collect
from backend.main import app, peers
from backend.normalize import Sensor, normalize


def payload():
    return dict(
        timestamp=datetime.now(timezone.utc).isoformat(),
        src_ip="192.0.2.8",
        src_country="BR",
        dst_port=443,
        protocol="tcp",
        attack_type="WAF block",
        severity="medium",
    )


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("CF_API_TOKEN", raising=False)
    monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")
    monkeypatch.setenv("INGEST_API_KEY", "test-fixture")
    monkeypatch.setenv("INGEST_PER_MINUTE", "1")
    with TestClient(app) as c:
        yield c


def test_normalize():
    row = normalize(Sensor(**payload()))
    assert row["origin"] == "BR" and row["protocol"] == "TCP"
    assert "192.0.2.8" not in str(row)


def test_routes(client):
    data = client.get("/api/summary?kind=l3").json()
    assert data["total"] == sum(p["value"] for p in data["series"])
    assert data["source"] == "demo" and data["pairs"]
    assert client.get("/api/timeseries?range=7d").status_code == 200
    for dim in ["origins", "targets", "vectors"]:
        assert client.get("/api/top/" + dim).json()
    assert client.get("/api/summary?range=3y").status_code == 422


def test_ingest_stream(client):
    data = payload()
    assert client.post("/ingest", json=data).status_code == 401
    headers = {"X-API-Key": "test-fixture"}
    assert (
        client.post(
            "/ingest", headers=headers, json=dict(data, dst_port=-1)
        ).status_code
        == 422
    )
    with client.websocket_connect("/ws/events") as ws:
        assert client.post("/ingest", headers=headers, json=data).status_code == 202
        row = ws.receive_json()
        while row["source"] != "sensor":
            row = ws.receive_json()
        assert row["vector"] == "WAF block" and data["src_ip"] not in str(row)
    assert client.get("/api/summary?kind=sensor").json()["total"] == 1
    assert client.post("/ingest", headers=headers, json=data).status_code == 429


def test_radar(monkeypatch):
    async def skip(_):
        pass

    monkeypatch.setattr(asyncio, "sleep", skip)

    def reply(request):
        path = request.url.path
        if path.endswith("timeseries"):
            result = {
                "serie_0": {"timestamps": ["2026-12-01T12:00:00Z"], "values": ["0.8"]}
            }
        elif "/summary/" in path:
            result = {"summary_0": {"UDP": "82.1"}}
        else:
            result = {
                "top_0": [
                    {
                        "originCountryAlpha2": "BR",
                        "targetCountryAlpha2": "US",
                        "value": "14.2",
                    }
                ]
            }
        return httpx.Response(200, json={"success": True, "result": result})

    async def run():
        async with httpx.AsyncClient(
            base_url="https://example.test/", transport=httpx.MockTransport(reply)
        ) as c:
            return await collect(c, "24h", "l3")

    row = asyncio.run(run())
    assert (
        row["total"] is None
        and row["peak"] == 0.8
        and row["pairs"][0]["target"] == "US"
    )


@pytest.mark.parametrize("kind", ["l7", "bot"])
def test_other_radar_datasets(kind, monkeypatch):
    async def skip(_):
        pass

    monkeypatch.setattr(asyncio, "sleep", skip)

    def reply(request):
        path = request.url.path
        if "timeseries" in path:
            result = {
                "serie_0": {
                    "timestamps": ["2026-12-01T12:00:00Z"],
                    "values": ["1"],
                    "bot": ["42"],
                }
            }
        elif "summary/bot_class" in path:
            result = {"summary_0": {"bot": "42", "human": "58"}}
        elif "summary" in path:
            result = {"summary_0": {"WAF": "60"}}
        else:
            result = {"top_0": []}
        return httpx.Response(200, json={"result": result, "success": True})

    async def run():
        async with httpx.AsyncClient(
            base_url="https://example.test/", transport=httpx.MockTransport(reply)
        ) as c:
            return await collect(c, "7d", kind)

    row = asyncio.run(run())
    assert row["series"] and row["feed"] and row["pairs"] == []
    if kind == "bot":
        assert row["botShare"] == 42
    else:
        assert row["vectors"][0]["name"] == "WAF"


def test_poll_retries_and_reuses_cache(monkeypatch):
    from backend import storage
    from backend.adapters import radar

    monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")
    monkeypatch.setenv("CF_API_TOKEN", "test-fixture")
    db = storage.connect()
    delays, calls, messages = [], [], []

    async def sleep(delay):
        delays.append(delay)

    async def fetch(client, window, kind):
        calls.append((window, kind))
        if len(calls) == 1:
            request = httpx.Request("GET", "https://example.test/")
            response = httpx.Response(
                429, request=request, headers={"Retry-After": "12"}
            )
            response.raise_for_status()
        return dict(radar.blank(kind), updated=int(radar.time.time()))

    monkeypatch.setattr(radar.asyncio, "sleep", sleep)
    monkeypatch.setattr(radar, "collect", fetch)
    asyncio.run(radar.poll(db, messages.append))
    asyncio.run(radar.poll(db, messages.append))
    assert delays == [12] and len(calls) == 7 and len(messages) == 6
    assert radar.view(db, "24h", "all")["updated"] is not None
    db.dispose()


def test_auth_before_body_parsing(client):
    for body in ("{}", "{"):
        response = client.post(
            "/ingest", content=body, headers={"Content-Type": "application/json"}
        )
        assert response.status_code == 401
    assert (
        client.post("/ingest", json={}, headers={"X-API-Key": "wrong"}).status_code
        == 401
    )


def test_disconnect_removes_subscriptions(client):
    for _ in range(50):
        with client.websocket_connect("/ws/events"):
            assert len(peers) == 1
        assert not peers
