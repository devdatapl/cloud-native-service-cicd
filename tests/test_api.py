import pytest
from fastapi.testclient import TestClient

from app.main import app, store

client = TestClient(app)


@pytest.fixture(autouse=True)
def empty_store():
    store.clear()
    yield
    store.clear()


def _create(name="widget", quantity=3, price_cents=250):
    resp = client.post(
        "/api/v1/items", json={"name": name, "quantity": quantity, "price_cents": price_cents}
    )
    assert resp.status_code == 201
    return resp.json()


def test_probes():
    assert client.get("/healthz").json() == {"status": "ok"}
    assert client.get("/readyz").json() == {"status": "ready"}


def test_readiness_fails_when_backend_is_down(monkeypatch):
    monkeypatch.setattr(store, "ping", lambda: False)
    assert client.get("/readyz").status_code == 503


def test_version_reports_build_metadata():
    body = client.get("/version").json()
    assert set(body) == {"service", "version", "git_sha"}


def test_create_get_list_delete_roundtrip():
    item = _create()
    assert client.get(f"/api/v1/items/{item['id']}").json() == item
    assert client.get("/api/v1/items").json() == [item]
    assert client.delete(f"/api/v1/items/{item['id']}").status_code == 204
    assert client.get(f"/api/v1/items/{item['id']}").status_code == 404


@pytest.mark.parametrize(
    "payload",
    [
        {"name": "", "quantity": 1, "price_cents": 1},
        {"name": "x", "quantity": -1, "price_cents": 1},
        {"name": "x", "quantity": 1, "price_cents": -5},
    ],
)
def test_invalid_payload_is_rejected(payload):
    assert client.post("/api/v1/items", json=payload).status_code == 422


def test_delete_unknown_item_returns_404():
    assert client.delete("/api/v1/items/does-not-exist").status_code == 404


def test_inventory_value():
    _create(quantity=2, price_cents=100)
    _create(quantity=1, price_cents=50)
    assert client.get("/api/v1/reports/inventory-value").json() == {
        "items": 2,
        "total_value_cents": 250,
    }


def test_simulated_latency(monkeypatch):
    monkeypatch.setenv("SIMULATED_LATENCY_MS", "1")
    assert client.get("/api/v1/reports/inventory-value").status_code == 200


def test_metrics_are_labelled_by_route_template_not_raw_path():
    item = _create()
    client.get(f"/api/v1/items/{item['id']}")
    client.get("/no/such/route")
    text = client.get("/metrics").text
    assert 'route="/api/v1/items/{item_id}"' in text
    assert item["id"] not in text
    assert 'route="unmatched"' in text
