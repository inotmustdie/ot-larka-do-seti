"""Тесты HTTP-слоя: формы ошибок, фильтры журнала, сверка."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import db
from app.main import app


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("LAREK_DB", str(tmp_path / "api.db"))
    with TestClient(app) as test_client:
        yield test_client


def test_health(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["ok"] is True


def test_state_has_store_and_catalog(client):
    state = client.get("/api/state").json()
    assert state["stores"][0]["tier"] == "kiosk"
    catalog = client.get("/api/catalog?store_id=1").json()
    assert len(catalog["items"]) == 18
    assert sum(1 for i in catalog["items"] if i["available"]) == 6


def test_supply_endpoint_returns_fresh_state(client):
    catalog = client.get("/api/catalog?store_id=1").json()
    milk = next(i for i in catalog["items"] if i["sku"] == "MILK")
    resp = client.post(
        "/api/supply",
        json={"store_id": 1, "items": [{"product_id": milk["id"], "qty": 5}]},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["qty"] == 5
    assert body["state"]["day"] == 0


def test_game_error_is_structured(client):
    resp = client.post("/api/supply", json={"store_id": 1, "items": [{"product_id": 1, "qty": 500}]})
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "capacity"
    assert "места" in resp.json()["error"]["message"]


def test_validation_error_for_zero_qty(client):
    resp = client.post("/api/supply", json={"store_id": 1, "items": [{"product_id": 1, "qty": 0}]})
    assert resp.status_code == 422


def test_operations_filters_and_pagination(client):
    client.post("/api/day/advance", json={"days": 6})
    ops = client.get("/api/operations?limit=5&page=1").json()
    assert ops["total"] > 0
    assert len(ops["items"]) <= 5
    assert ops["pages"] >= 1

    sales = client.get("/api/operations?types=sale&limit=50").json()
    assert all(item["type"] == "sale" for item in sales["items"])

    found = client.get("/api/operations?q=Хлеб&limit=50").json()
    assert found["total"] > 0


def test_reconcile_endpoint_is_clean_after_play(client):
    client.post("/api/day/advance", json={"days": 10})
    rec = client.get("/api/analytics/reconcile").json()
    assert rec["ok"] is True
    assert rec["stores"][0]["cash_diff_cents"] == 0
    assert rec["stores"][0]["stock_mismatches"] == []


def test_reconcile_detects_tampering(client):
    from app import db

    with db.get_conn() as conn:
        conn.execute("UPDATE stores SET cash_cents = cash_cents + 12345 WHERE id = 1")
    rec = client.get("/api/analytics/reconcile").json()
    assert rec["ok"] is False
    assert rec["stores"][0]["cash_diff_cents"] == 12345


def test_reset_game_returns_clean_state(client):
    client.post("/api/day/advance", json={"days": 3})
    resp = client.post("/api/game/reset")
    assert resp.status_code == 200
    assert resp.json()["state"]["day"] == 0
    assert resp.json()["state"]["cash_total_cents"] == db.START_CASH_CENTS


def test_concurrent_requests_use_separate_connections(client):
    """FastAPI выполняет sync-эндпоинты в пуле потоков: соединение не должно
    быть привязано к потоку, иначе часть запросов падает с ProgrammingError."""
    from concurrent.futures import ThreadPoolExecutor

    urls = [
        "/api/state",
        "/api/analytics/reconcile",
        "/api/analytics/summary",
        "/api/operations?limit=5",
    ] * 4
    with ThreadPoolExecutor(max_workers=8) as pool:
        codes = list(pool.map(lambda url: client.get(url).status_code, urls))
    assert codes == [200] * len(urls)
