"""Тесты игрового движка: деньги, остатки и адаптация.

Главная проверка — инвариант «итоги сходятся с журналом»: после любых
действий пересчёт из operations совпадает с кэшем stores.cash_cents и stock.qty.
"""

from __future__ import annotations

import sqlite3

import pytest

from app import db, engine


@pytest.fixture()
def conn(tmp_path, monkeypatch):
    monkeypatch.setenv("LAREK_DB", str(tmp_path / "test.db"))
    with db.get_conn() as connection:
        db.init_db(connection)
        yield connection


def kiosk(conn: sqlite3.Connection) -> sqlite3.Row:
    return conn.execute("SELECT * FROM stores ORDER BY id LIMIT 1").fetchone()


def stock_of(conn: sqlite3.Connection, store_id: int, sku: str) -> int:
    row = conn.execute(
        """SELECT s.qty FROM stock s JOIN products p ON p.id = s.product_id
           WHERE s.store_id = ? AND p.sku = ?""",
        (store_id, sku),
    ).fetchone()
    return int(row["qty"]) if row else 0


def cash_of(conn: sqlite3.Connection, store_id: int) -> int:
    return int(conn.execute("SELECT cash_cents FROM stores WHERE id = ?", (store_id,)).fetchone()[0])


def product_id(conn: sqlite3.Connection, sku: str) -> int:
    return int(conn.execute("SELECT id FROM products WHERE sku = ?", (sku,)).fetchone()["id"])


def test_start_state_is_consistent(conn):
    state = engine.get_state(conn)
    assert state["day"] == 0
    assert len(state["stores"]) == 1
    assert state["stores"][0]["tier"] == "kiosk"
    assert state["cash_total_cents"] == db.START_CASH_CENTS


def test_supply_moves_cash_and_stock(conn):
    store = kiosk(conn)
    pid = product_id(conn, "MILK")
    before_cash = cash_of(conn, store["id"])
    before_qty = stock_of(conn, store["id"], "MILK")

    result = engine.supply(conn, store["id"], [{"product_id": pid, "qty": 10}])

    assert result["qty"] == 10
    assert stock_of(conn, store["id"], "MILK") == before_qty + 10
    assert cash_of(conn, store["id"]) == before_cash - result["cost_cents"]


def test_supply_rejects_when_cash_is_short(conn):
    store = kiosk(conn)
    pid = product_id(conn, "MILK")
    engine.withdraw(conn, store["id"], cash_of(conn, store["id"]) - 1000)
    with pytest.raises(engine.GameError) as err:
        engine.supply(conn, store["id"], [{"product_id": pid, "qty": 100}])
    assert err.value.code == "not_enough_cash"


def test_supply_rejects_when_warehouse_is_full(conn):
    store = kiosk(conn)
    pid = product_id(conn, "MILK")
    with pytest.raises(engine.GameError) as err:
        engine.supply(conn, store["id"], [{"product_id": pid, "qty": 500}])
    assert err.value.code == "capacity"


def test_supply_rejects_product_not_in_tier(conn):
    store = kiosk(conn)
    pid = product_id(conn, "SALMON")  # доступен только на этапе сети
    with pytest.raises(engine.GameError) as err:
        engine.supply(conn, store["id"], [{"product_id": pid, "qty": 1}])
    assert err.value.code == "tier_locked"


def test_day_sells_only_available_stock(conn):
    store = kiosk(conn)
    engine.advance_days(conn, 5)
    assert stock_of(conn, store["id"], "MILK") >= 0

    stats = conn.execute(
        "SELECT SUM(units_sold) AS sold, SUM(lost_units) AS lost FROM day_stats"
    ).fetchone()
    assert stats["sold"] > 0
    assert stats["lost"] > 0  # полки пустеют, если не закупать


def test_cash_and_stock_reconcile_after_many_operations(conn):
    store = kiosk(conn)
    pid = product_id(conn, "BREAD")
    for _ in range(3):
        engine.supply(conn, store["id"], [{"product_id": pid, "qty": 20}])
        engine.advance_days(conn, 2)
    engine.withdraw(conn, store["id"], 1000)
    engine.advance_days(conn, 3)

    stores = conn.execute("SELECT * FROM stores").fetchall()
    for s in stores:
        initial = int(s["initial_cents"])
        flows = conn.execute(
            "SELECT COALESCE(SUM(amount_cents),0) AS n FROM operations WHERE store_id = ?",
            (s["id"],),
        ).fetchone()["n"]
        assert int(s["cash_cents"]) == initial + int(flows)

        ledger = conn.execute(
            """SELECT COALESCE(SUM(CASE WHEN o.type IN ('opening','supply','auto_supply')
                                       THEN oi.qty ELSE -oi.qty END), 0) AS n
               FROM operation_items oi JOIN operations o ON o.id = oi.operation_id
               WHERE o.store_id = ?""",
            (s["id"],),
        ).fetchone()["n"]
        actual = conn.execute(
            "SELECT COALESCE(SUM(qty),0) AS n FROM stock WHERE store_id = ?", (s["id"],)
        ).fetchone()["n"]
        assert int(ledger) == int(actual)


def test_automation_orders_when_stock_is_low(conn):
    store = kiosk(conn)
    pid = product_id(conn, "MILK")
    engine.add_rule(conn, store["id"], pid, threshold=5, order_qty=10)

    # выставляем остаток ниже порога
    conn.execute(
        "UPDATE stock SET qty = 2 WHERE store_id = ? AND product_id = ?", (store["id"], pid)
    )
    engine.advance_days(conn, 1)

    ops = conn.execute("SELECT type, note FROM operations WHERE type = 'auto_supply'").fetchall()
    assert len(ops) == 1
    rule = conn.execute("SELECT * FROM automation_rules").fetchone()
    assert rule["triggers"] == 1
    assert rule["last_triggered_day"] == 1


def test_automation_skips_when_warehouse_is_full(conn):
    store = kiosk(conn)
    pid = product_id(conn, "MILK")
    used = conn.execute(
        "SELECT COALESCE(SUM(qty),0) AS n FROM stock WHERE store_id = ?", (store["id"],)
    ).fetchone()["n"]
    conn.execute("UPDATE stores SET capacity = ? WHERE id = ?", (used, store["id"]))
    engine.add_rule(conn, store["id"], pid, threshold=1000, order_qty=10)
    engine.advance_days(conn, 1)
    blocked = conn.execute("SELECT COUNT(*) AS n FROM events WHERE kind = 'auto_blocked'").fetchone()["n"]
    assert blocked >= 1
    auto = conn.execute("SELECT COUNT(*) AS n FROM operations WHERE type = 'auto_supply'").fetchone()["n"]
    assert auto == 0


def test_adaptation_raises_weight_on_stockout_and_resets(conn):
    store = kiosk(conn)
    # обнуляем всё, кроме молока, чтобы получить гарантированный дефицит
    conn.execute("DELETE FROM stock WHERE store_id = ?", (store["id"],))
    pid = product_id(conn, "MILK")
    conn.execute(
        "INSERT INTO stock(store_id, product_id, qty, price_cents) VALUES (?, ?, 0, 7900)",
        (store["id"], pid),
    )
    conn.execute(
        """INSERT INTO demand_state(store_id, product_id, weight, updated_day, signal)
           VALUES (?, ?, 1.0, 0, '')
           ON CONFLICT(store_id, product_id) DO UPDATE SET weight = 1.0""",
        (store["id"], pid),
    )
    engine.advance_days(conn, 1)

    weight = conn.execute(
        "SELECT weight FROM demand_state WHERE store_id = ? AND product_id = ?",
        (store["id"], pid),
    ).fetchone()["weight"]
    assert weight > 1.0

    engine.reset_adaptation(conn, store["id"])
    weight = conn.execute(
        "SELECT weight FROM demand_state WHERE store_id = ? AND product_id = ?",
        (store["id"], pid),
    ).fetchone()["weight"]
    assert weight == 1.0


def test_adaptation_is_bounded(conn):
    store = kiosk(conn)
    conn.execute("DELETE FROM stock WHERE store_id = ?", (store["id"],))
    pid = product_id(conn, "WATER")
    conn.execute(
        "INSERT INTO stock(store_id, product_id, qty, price_cents) VALUES (?, ?, 0, 2900)",
        (store["id"], pid),
    )
    engine.advance_days(conn, 90)
    weight = conn.execute(
        "SELECT weight FROM demand_state WHERE store_id = ? AND product_id = ?",
        (store["id"], pid),
    ).fetchone()["weight"]
    assert weight <= engine.WEIGHT_MAX


def test_adaptation_keeps_weight_for_normal_buffer(conn):
    """Запас на 3 дня не считается затовариванием и не роняет вес."""
    store = kiosk(conn)
    conn.execute("DELETE FROM stock WHERE store_id = ?", (store["id"],))
    pid = product_id(conn, "MILK")
    conn.execute(
        "INSERT INTO stock(store_id, product_id, qty, price_cents) VALUES (?, ?, 54, 7900)",
        (store["id"], pid),
    )
    conn.execute(
        """INSERT INTO demand_state(store_id, product_id, weight, updated_day, signal)
           VALUES (?, ?, 1.0, 0, '')
           ON CONFLICT(store_id, product_id) DO UPDATE SET weight = 1.0""",
        (store["id"], pid),
    )
    engine.advance_days(conn, 1)
    weight = conn.execute(
        "SELECT weight FROM demand_state WHERE store_id = ? AND product_id = ?",
        (store["id"], pid),
    ).fetchone()["weight"]
    assert weight >= 0.99


def test_upgrade_requires_money_and_changes_tier(conn):
    store = kiosk(conn)
    with pytest.raises(engine.GameError) as err:
        engine.upgrade_store(conn, store["id"])
    assert err.value.code == "not_enough_cash"

    # пополняем кассу продажами «с потолка» нельзя, поэтому кладём капитал операцией
    conn.execute("UPDATE stores SET cash_cents = cash_cents + 4000000 WHERE id = ?", (store["id"],))
    conn.execute(
        "INSERT INTO operations(day, ts, type, store_id, amount_cents, note) VALUES (0, 'x', 'adjust', ?, 4000000, 'тест')",
        (store["id"],),
    )
    engine.upgrade_store(conn, store["id"])
    updated = kiosk(conn)
    assert updated["tier"] == "shop"
    assert updated["capacity"] == db.TIERS["shop"]["capacity"]


def test_withdraw_does_not_touch_store_cash_after_limit(conn):
    store = kiosk(conn)
    with pytest.raises(engine.GameError):
        engine.withdraw(conn, store["id"], 10**9)
    engine.withdraw(conn, store["id"], 5000)
    state = engine.get_state(conn)
    assert state["pocket_cents"] == 5000
