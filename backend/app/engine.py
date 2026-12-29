"""Игровая логика: день, продажи, закупки, автоматизация, адаптация спроса.

Все изменения денег и остатков проходят через журнал операций (`operations` /
`operation_items`). Поля `stores.cash_cents` и `stock.qty` — это кэш, который
всегда можно пересчитать из журнала; эндпоинт /api/analytics/reconcile так и
делает и показывает расхождение, если оно когда-нибудь появится.
"""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional

from . import db

TIER_RANK = {"kiosk": 0, "shop": 1, "chain": 2}
MAX_DAYS_PER_CALL = 120
FREE_DELIVERY_FROM_CENTS = 5_000_00
DELIVERY_FEE_CENTS = 300_00
CHAIN_DISCOUNT = 0.05
WEEKDAY_BOOST = 1.25
WEIGHT_MIN = 0.5
WEIGHT_MAX = 1.8


class GameError(Exception):
    """Ошибка игрового правила, которую нужно показать пользователю."""

    def __init__(self, message: str, code: str = "game_error", data: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        self.message = message
        self.code = code
        self.data = data or {}


# ---------------------------------------------------------------- утилиты


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def rand01(*parts: Any) -> float:
    """Детерминированный «шум»: один и тот же день всегда даёт те же числа."""
    raw = "|".join(str(p) for p in parts).encode("utf-8")
    digest = hashlib.sha256(raw).digest()
    return int.from_bytes(digest[:8], "big") / 2**64


def tier_cfg(tier: str) -> Dict[str, Any]:
    return db.TIERS[tier]


def get_day(conn: sqlite3.Connection) -> int:
    return int(db.get_meta(conn, "day", "0"))


def total_qty(conn: sqlite3.Connection, store_id: int) -> int:
    row = conn.execute(
        "SELECT COALESCE(SUM(qty), 0) AS n FROM stock WHERE store_id = ?", (store_id,)
    ).fetchone()
    return int(row["n"])


def add_cash(conn: sqlite3.Connection, store_id: int, delta: int) -> None:
    conn.execute(
        "UPDATE stores SET cash_cents = cash_cents + ? WHERE id = ?", (delta, store_id)
    )


def record_op(
    conn: sqlite3.Connection,
    day: int,
    op_type: str,
    store_id: Optional[int],
    amount_cents: int,
    note: str,
    items: Optional[Iterable[Dict[str, Any]]] = None,
    meta: Optional[Dict[str, Any]] = None,
) -> int:
    cur = conn.execute(
        """INSERT INTO operations(day, ts, type, store_id, amount_cents, note, meta_json)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (day, now_iso(), op_type, store_id, amount_cents, note, json.dumps(meta or {}, ensure_ascii=False)),
    )
    op_id = int(cur.lastrowid)
    for item in items or []:
        conn.execute(
            """INSERT INTO operation_items(operation_id, product_id, qty, unit_cents, amount_cents)
               VALUES (?, ?, ?, ?, ?)""",
            (
                op_id,
                int(item["product_id"]),
                int(item["qty"]),
                int(item["unit_cents"]),
                int(item["amount_cents"]),
            ),
        )
    return op_id


def add_event(conn: sqlite3.Connection, day: int, kind: str, message: str) -> None:
    conn.execute(
        "INSERT INTO events(day, kind, message) VALUES (?, ?, ?)", (day, kind, message)
    )


def get_store(conn: sqlite3.Connection, store_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM stores WHERE id = ?", (store_id,)).fetchone()
    if row is None:
        raise GameError("Магазин не найден", "store_not_found")
    return row


def get_product(conn: sqlite3.Connection, product_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
    if row is None:
        raise GameError("Товар не найден", "product_not_found")
    return row


def price_elasticity(base_price: int, price: int) -> float:
    """Повышение цены на 10% снижает спрос примерно на 13% (эластичность 1.3)."""
    if price <= 0:
        return 1.0
    factor = (base_price / price) ** 1.3
    return max(0.35, min(1.6, factor))


def delivery_fee(subtotal_cents: int) -> int:
    return 0 if subtotal_cents >= FREE_DELIVERY_FROM_CENTS else DELIVERY_FEE_CENTS


def supply_cost(conn: sqlite3.Connection, store: sqlite3.Row, items: List[Dict[str, int]]) -> Dict[str, int]:
    subtotal = 0
    qty_total = 0
    for item in items:
        product = get_product(conn, item["product_id"])
        subtotal += int(product["cost_cents"]) * int(item["qty"])
        qty_total += int(item["qty"])
    discount = int(round(subtotal * CHAIN_DISCOUNT)) if store["tier"] == "chain" else 0
    after_discount = subtotal - discount
    fee = delivery_fee(after_discount)
    return {
        "subtotal_cents": subtotal,
        "discount_cents": discount,
        "delivery_cents": fee,
        "total_cents": after_discount + fee,
        "qty": qty_total,
    }


# ---------------------------------------------------------------- день


def advance_days(conn: sqlite3.Connection, days: int = 1) -> Dict[str, Any]:
    if days < 1 or days > MAX_DAYS_PER_CALL:
        raise GameError(
            f"За один раз можно прокрутить от 1 до {MAX_DAYS_PER_CALL} дней",
            "bad_days",
        )
    summaries: List[Dict[str, Any]] = []
    with db.tx(conn):
        for _ in range(days):
            day = get_day(conn) + 1
            summaries.append(run_day(conn, day))
            db.set_meta(conn, "day", str(day))
    return {"day": get_day(conn), "days": summaries}


def run_day(conn: sqlite3.Connection, day: int) -> Dict[str, Any]:
    stores = conn.execute("SELECT * FROM stores WHERE is_active = 1 ORDER BY id").fetchall()

    for store in stores:
        run_automation(conn, store, day)

    per_store: List[Dict[str, Any]] = []
    for store in stores:
        per_store.append(run_sales(conn, store, day))

    for store in stores:
        rent = int(store["rent_cents"])
        add_cash(conn, int(store["id"]), -rent)
        record_op(
            conn,
            day,
            "rent",
            int(store["id"]),
            -rent,
            f"Аренда и коммунальные: {tier_cfg(store['tier'])['label']}",
        )

    total_revenue = sum(s["revenue_cents"] for s in per_store)
    total_lost = sum(s["lost_units"] for s in per_store)
    add_event(
        conn,
        day,
        "day",
        f"День {day}: выручка {total_revenue / 100:,.0f} ₽, "
        f"упущено из-за пустых полок {total_lost} шт.".replace(",", " "),
    )
    return {
        "day": day,
        "stores": per_store,
        "revenue_cents": total_revenue,
        "lost_units": total_lost,
    }


def run_automation(conn: sqlite3.Connection, store: sqlite3.Row, day: int) -> List[Dict[str, Any]]:
    store_id = int(store["id"])
    rules = conn.execute(
        "SELECT * FROM automation_rules WHERE store_id = ? AND enabled = 1 ORDER BY id",
        (store_id,),
    ).fetchall()
    applied: List[Dict[str, Any]] = []

    for rule in rules:
        if rule["product_id"] is not None:
            row = conn.execute(
                "SELECT * FROM stock WHERE store_id = ? AND product_id = ?",
                (store_id, rule["product_id"]),
            ).fetchone()
            qty = int(row["qty"]) if row else 0
            if qty > int(rule["threshold"]):
                continue
            target_product = int(rule["product_id"])
        else:
            row = conn.execute(
                """SELECT s.* FROM stock s
                   JOIN products p ON p.id = s.product_id
                   WHERE s.store_id = ?
                   ORDER BY s.qty ASC, s.product_id LIMIT 1""",
                (store_id,),
            ).fetchone()
            if row is None or int(row["qty"]) > int(rule["threshold"]):
                continue
            target_product = int(row["product_id"])
            qty = int(row["qty"])

        product = get_product(conn, target_product)
        if TIER_RANK[product["min_tier"]] > TIER_RANK[store["tier"]]:
            continue

        want = int(rule["order_qty"])
        capacity = int(store["capacity"])
        free_space = capacity - total_qty(conn, store_id)
        qty_to_order = max(0, min(want, free_space))
        if qty_to_order == 0:
            add_event(
                conn,
                day,
                "auto_blocked",
                f"{store['name']}: автоматизация не смогла заказать «{product['name']}» — склад заполнен.",
            )
            continue

        cost = supply_cost(conn, store, [{"product_id": target_product, "qty": qty_to_order}])
        total = cost["total_cents"]
        cash_now = int(
            conn.execute("SELECT cash_cents FROM stores WHERE id = ?", (store_id,)).fetchone()["cash_cents"]
        )
        if cash_now < total:
            add_event(
                conn,
                day,
                "auto_blocked",
                f"{store['name']}: автоматизация не смогла заказать «{product['name']}» — "
                f"нужно {total / 100:,.0f} ₽, в кассе {cash_now / 100:,.0f} ₽.".replace(",", " "),
            )
            continue

        op_id = record_op(
            conn,
            day,
            "auto_supply",
            store_id,
            -total,
            f"Автоматизация: «{product['name']}», остаток {qty} ≤ порога {int(rule['threshold'])}",
            items=[
                {
                    "product_id": target_product,
                    "qty": qty_to_order,
                    "unit_cents": int(product["cost_cents"]),
                    "amount_cents": int(product["cost_cents"]) * qty_to_order,
                }
            ],
            meta={"rule_id": int(rule["id"]), "delivery_cents": cost["delivery_cents"]},
        )
        add_cash(conn, store_id, -total)
        conn.execute(
            """INSERT INTO stock(store_id, product_id, qty, price_cents)
               VALUES (?, ?, 0, ?)
               ON CONFLICT(store_id, product_id) DO NOTHING""",
            (store_id, target_product, int(product["price_cents"])),
        )
        conn.execute(
            "UPDATE stock SET qty = qty + ? WHERE store_id = ? AND product_id = ?",
            (qty_to_order, store_id, target_product),
        )
        conn.execute(
            """UPDATE automation_rules
               SET last_triggered_day = ?, triggers = triggers + 1
               WHERE id = ?""",
            (day, int(rule["id"])),
        )
        applied.append(
            {
                "rule_id": int(rule["id"]),
                "product": product["name"],
                "qty": qty_to_order,
                "cost_cents": total,
                "operation_id": op_id,
            }
        )
        add_event(
            conn,
            day,
            "auto",
            f"Автоматизация: «{product['name']}» × {qty_to_order} шт. за "
            f"{total / 100:,.0f} ₽ (остаток был {qty} шт.).".replace(",", " "),
        )

    return applied


def run_sales(conn: sqlite3.Connection, store: sqlite3.Row, day: int) -> Dict[str, Any]:
    store_id = int(store["id"])
    tier_mult = float(tier_cfg(store["tier"])["demand_mult"])
    weekday_mult = WEEKDAY_BOOST if day % 7 in (5, 6) else 1.0
    seed = db.get_meta(conn, "seed", "larek")

    rows = conn.execute(
        """SELECT s.qty, s.price_cents AS sale_price,
                  p.id, p.name, p.cost_cents, p.price_cents AS base_price,
                  p.base_demand, p.min_tier
           FROM stock s
           JOIN products p ON p.id = s.product_id
           WHERE s.store_id = ? AND p.is_active = 1
           ORDER BY p.id""",
        (store_id,),
    ).fetchall()

    revenue = 0
    cogs = 0
    units_sold = 0
    lost_units = 0
    demand_total = 0
    items: List[Dict[str, Any]] = []
    adaptation_queue: List[Dict[str, Any]] = []

    for row in rows:
        if TIER_RANK[row["min_tier"]] > TIER_RANK[store["tier"]]:
            continue
        product_id = int(row["id"])
        qty_before = int(row["qty"])
        weight_row = conn.execute(
            "SELECT weight FROM demand_state WHERE store_id = ? AND product_id = ?",
            (store_id, product_id),
        ).fetchone()
        weight = float(weight_row["weight"]) if weight_row else 1.0

        noise = 0.8 + 0.4 * rand01(seed, "demand", store_id, product_id, day)
        sale_price = int(row["sale_price"])
        base_price = int(row["base_price"])
        # Цена в stock — фактическая; в products — базовая для расчёта эластичности.
        elasticity = price_elasticity(base_price, sale_price)
        expected_daily = (
            float(row["base_demand"]) * tier_mult * weekday_mult * elasticity
        )
        lam = expected_daily * weight * noise
        demand = max(0, int(round(lam)))
        sold = min(demand, qty_before)
        lost = demand - sold

        if sold > 0:
            amount = sold * sale_price
            revenue += amount
            cogs += sold * int(row["cost_cents"])
            units_sold += sold
            items.append(
                {
                    "product_id": product_id,
                    "qty": sold,
                    "unit_cents": sale_price,
                    "amount_cents": amount,
                }
            )
            conn.execute(
                "UPDATE stock SET qty = qty - ? WHERE store_id = ? AND product_id = ?",
                (sold, store_id, product_id),
            )
        lost_units += lost
        demand_total += demand

        adaptation_queue.append(
            {
                "product_id": product_id,
                "name": row["name"],
                "weight": weight,
                "demand": demand,
                "sold": sold,
                "lost": lost,
                "stock_before": qty_before,
                "expected": expected_daily,
            }
        )

    if revenue > 0:
        record_op(
            conn,
            day,
            "sale",
            store_id,
            revenue,
            f"Продажи за день {day}",
            items=items,
            meta={"units": units_sold, "cogs_cents": cogs},
        )
        add_cash(conn, store_id, revenue)

    customers = int(round(demand_total / 1.8)) if demand_total else 0
    conn.execute(
        """INSERT INTO day_stats(day, store_id, revenue_cents, cogs_cents, units_sold, lost_units, customers)
           VALUES (?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(day, store_id) DO UPDATE SET
             revenue_cents = excluded.revenue_cents,
             cogs_cents = excluded.cogs_cents,
             units_sold = excluded.units_sold,
             lost_units = excluded.lost_units,
             customers = excluded.customers""",
        (day, store_id, revenue, cogs, units_sold, lost_units, customers),
    )

    adapt_demand(conn, store_id, day, adaptation_queue)

    return {
        "store_id": store_id,
        "revenue_cents": revenue,
        "cogs_cents": cogs,
        "units_sold": units_sold,
        "lost_units": lost_units,
        "customers": customers,
    }


def adapt_demand(
    conn: sqlite3.Connection, store_id: int, day: int, rows: List[Dict[str, Any]]
) -> None:
    """Адаптация спроса по фактическим продажам.

    Правила (продублированы в README и в интерфейсе):
    * был дефицит (спрос > остатка) — вес +4%, но не выше 1.8;
    * товар залежался: запас больше четырёх дней продаж, а берут меньше 60%
      ожидаемого — вес −4%, но не ниже 0.5;
    * иначе вес плавно тянется к 1.0 (по 2% от разрыва) — чтобы разовые всплески
      не завышали спрос навсегда.

    Порог «четыре дня» важен: обычный запас на 2–3 дня не должен считаться
    затовариванием, иначе вес уходил бы в минимум при нормальной работе.
    """
    for row in rows:
        product_id = row["product_id"]
        weight = float(row["weight"])
        new_weight = weight
        reason = ""
        stock_before = int(row["stock_before"])
        sold = int(row["sold"])
        lost = int(row["lost"])
        expected = max(0.5, float(row.get("expected", 1.0)))

        if lost > 0:
            new_weight = min(WEIGHT_MAX, weight * 1.04)
            reason = "дефицит: спрос превысил остаток"
        elif stock_before > 4 * expected and sold < 0.6 * expected:
            new_weight = max(WEIGHT_MIN, weight * 0.96)
            reason = "затоваривание: запас больше 4 дней, продажи ниже ожидаемых"
        else:
            new_weight = weight + 0.02 * (1.0 - weight)
            reason = "плавный возврат к базовому спросу"

        new_weight = round(max(WEIGHT_MIN, min(WEIGHT_MAX, new_weight)), 3)
        if abs(new_weight - weight) < 0.004:
            continue

        conn.execute(
            """INSERT INTO demand_state(store_id, product_id, weight, updated_day, signal)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(store_id, product_id) DO UPDATE SET
                 weight = excluded.weight,
                 updated_day = excluded.updated_day,
                 signal = excluded.signal""",
            (store_id, product_id, new_weight, day, reason),
        )

        # Плавный дрейф к базе не пишем в журнал: он не вызван данными игрока
        # и только зашумлял бы историю. В журнал попадают значимые сигналы.
        if reason.startswith("плавный"):
            continue

        conn.execute(
            """INSERT INTO adaptation_log(day, store_id, product_id, old_weight, new_weight, reason, data_json)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                day,
                store_id,
                product_id,
                weight,
                new_weight,
                reason,
                json.dumps(
                    {
                        "demand": int(row["demand"]),
                        "sold": sold,
                        "lost": lost,
                        "stock_before": stock_before,
                    },
                    ensure_ascii=False,
                ),
            ),
        )


# ---------------------------------------------------------------- действия


def supply(conn: sqlite3.Connection, store_id: int, items: List[Dict[str, int]]) -> Dict[str, Any]:
    store = get_store(conn, store_id)
    if not items:
        raise GameError("Добавьте хотя бы один товар в заказ", "empty_supply")

    clean: Dict[int, int] = {}
    for item in items:
        product_id = int(item["product_id"])
        qty = int(item["qty"])
        if qty <= 0:
            continue
        if qty > 5000:
            raise GameError("Слишком большая партия для одной позиции", "too_many")
        clean[product_id] = clean.get(product_id, 0) + qty

    if not clean:
        raise GameError("Количество должно быть больше нуля", "bad_qty")

    for product_id, qty in clean.items():
        product = get_product(conn, product_id)
        if TIER_RANK[product["min_tier"]] > TIER_RANK[store["tier"]]:
            raise GameError(
                f"«{product['name']}» недоступен для формата «{tier_cfg(store['tier'])['label']}»",
                "tier_locked",
            )

    qty_total = sum(clean.values())
    free_space = int(store["capacity"]) - total_qty(conn, store_id)
    if qty_total > free_space:
        raise GameError(
            f"Не хватает места на складе: свободно {free_space} шт., в заказе {qty_total} шт. "
            f"Расширьте формат магазина, чтобы увеличить склад.",
            "capacity",
            {"free_space": free_space, "requested": qty_total},
        )

    payload = [{"product_id": pid, "qty": qty} for pid, qty in clean.items()]
    cost = supply_cost(conn, store, payload)
    if int(store["cash_cents"]) < cost["total_cents"]:
        raise GameError(
            f"Не хватает денег: заказ стоит {cost['total_cents'] / 100:,.0f} ₽, "
            f"в кассе {int(store['cash_cents']) / 100:,.0f} ₽.".replace(",", " "),
            "not_enough_cash",
            {"required_cents": cost["total_cents"], "available_cents": int(store["cash_cents"])},
        )

    day = get_day(conn)
    op_items = []
    for pid, qty in clean.items():
        product = get_product(conn, pid)
        op_items.append(
            {
                "product_id": pid,
                "qty": qty,
                "unit_cents": int(product["cost_cents"]),
                "amount_cents": int(product["cost_cents"]) * qty,
            }
        )

    with db.tx(conn):
        op_id = record_op(
            conn,
            day,
            "supply",
            store_id,
            -cost["total_cents"],
            f"Закупка: {qty_total} шт., доставка {cost['delivery_cents'] / 100:,.0f} ₽".replace(",", " "),
            items=op_items,
            meta={
                "subtotal_cents": cost["subtotal_cents"],
                "discount_cents": cost["discount_cents"],
                "delivery_cents": cost["delivery_cents"],
            },
        )
        add_cash(conn, store_id, -cost["total_cents"])
        for pid, qty in clean.items():
            product = get_product(conn, pid)
            conn.execute(
                """INSERT INTO stock(store_id, product_id, qty, price_cents)
                   VALUES (?, ?, 0, ?)
                   ON CONFLICT(store_id, product_id) DO NOTHING""",
                (store_id, pid, int(product["price_cents"])),
            )
            conn.execute(
                "UPDATE stock SET qty = qty + ? WHERE store_id = ? AND product_id = ?",
                (qty, store_id, pid),
            )
        add_event(
            conn,
            day,
            "supply",
            f"{store['name']}: поставка {qty_total} шт. на {cost['total_cents'] / 100:,.0f} ₽.".replace(",", " "),
        )

    return {
        "operation_id": op_id,
        "qty": qty_total,
        "cost_cents": cost["total_cents"],
        "cash_cents": int(get_store(conn, store_id)["cash_cents"]),
    }


def withdraw(conn: sqlite3.Connection, store_id: int, amount_cents: int) -> Dict[str, Any]:
    store = get_store(conn, store_id)
    if amount_cents <= 0:
        raise GameError("Сумма изъятия должна быть больше нуля", "bad_amount")
    if amount_cents > int(store["cash_cents"]):
        raise GameError(
            f"В кассе только {int(store['cash_cents']) / 100:,.0f} ₽".replace(",", " "),
            "not_enough_cash",
        )
    day = get_day(conn)
    with db.tx(conn):
        record_op(
            conn,
            day,
            "withdraw",
            store_id,
            -amount_cents,
            "Изъятие прибыли владельцем",
            meta={"pocket_cents": amount_cents},
        )
        add_cash(conn, store_id, -amount_cents)
        add_event(
            conn,
            day,
            "withdraw",
            f"Владелец забрал {amount_cents / 100:,.0f} ₽ из кассы.".replace(",", " "),
        )
    return {"withdrawn_cents": amount_cents, "cash_cents": int(get_store(conn, store_id)["cash_cents"])}


def set_price(conn: sqlite3.Connection, store_id: int, product_id: int, price_cents: int) -> Dict[str, Any]:
    store = get_store(conn, store_id)
    product = get_product(conn, product_id)
    if TIER_RANK[product["min_tier"]] > TIER_RANK[store["tier"]]:
        raise GameError("Этот товар недоступен для текущего формата", "tier_locked")
    low = int(round(int(product["price_cents"]) * 0.5))
    high = int(round(int(product["price_cents"]) * 3))
    if price_cents < low or price_cents > high:
        raise GameError(
            f"Цена должна быть в диапазоне {low / 100:,.0f}–{high / 100:,.0f} ₽".replace(",", " "),
            "price_bounds",
        )
    row = conn.execute(
        "SELECT 1 FROM stock WHERE store_id = ? AND product_id = ?", (store_id, product_id)
    ).fetchone()
    if row is None:
        raise GameError("Этого товара нет в ассортименте магазина", "not_stocked")
    with db.tx(conn):
        conn.execute(
            "UPDATE stock SET price_cents = ? WHERE store_id = ? AND product_id = ?",
            (price_cents, store_id, product_id),
        )
    return {"product_id": product_id, "price_cents": price_cents}


def upgrade_store(conn: sqlite3.Connection, store_id: int) -> Dict[str, Any]:
    store = get_store(conn, store_id)
    tier = store["tier"]
    cfg = tier_cfg(tier)
    if cfg["upgrade_to"] is None:
        raise GameError("Это максимальный формат", "max_tier")
    cost = int(cfg["upgrade_cost_cents"])
    if int(store["cash_cents"]) < cost:
        raise GameError(
            f"Для расширения нужно {cost / 100:,.0f} ₽, в кассе {int(store['cash_cents']) / 100:,.0f} ₽.".replace(
                ",", " "
            ),
            "not_enough_cash",
            {"required_cents": cost, "available_cents": int(store["cash_cents"])},
        )
    new_tier = cfg["upgrade_to"]
    new_cfg = tier_cfg(new_tier)
    day = get_day(conn)
    with db.tx(conn):
        record_op(
            conn,
            day,
            "capex",
            store_id,
            -cost,
            f"Расширение: {tier_cfg(tier)['label']} → {new_cfg['label']}",
            meta={"from_tier": tier, "to_tier": new_tier},
        )
        add_cash(conn, store_id, -cost)
        conn.execute(
            "UPDATE stores SET tier = ?, capacity = ?, rent_cents = ? WHERE id = ?",
            (new_tier, int(new_cfg["capacity"]), int(new_cfg["rent_cents"]), store_id),
        )
        unlocked = conn.execute(
            "SELECT COUNT(*) AS n FROM products WHERE min_tier = ? AND is_active = 1", (new_tier,)
        ).fetchone()["n"]
        add_event(
            conn,
            day,
            "upgrade",
            f"{store['name']} расширен до формата «{new_cfg['label']}» за {cost / 100:,.0f} ₽. "
            f"Новых товаров в ассортименте: {unlocked}.".replace(",", " "),
        )
    return {"store_id": store_id, "tier": new_tier, "spent_cents": cost}


def create_store(conn: sqlite3.Connection, name: str, city: str) -> Dict[str, Any]:
    parent = conn.execute(
        "SELECT * FROM stores WHERE tier = 'chain' AND is_active = 1 ORDER BY id LIMIT 1"
    ).fetchone()
    if parent is None:
        raise GameError("Новую точку можно открыть только на этапе торговой сети", "tier_locked")
    name = (name or "").strip()
    if len(name) < 2:
        raise GameError("Придумайте название точки (минимум 2 символа)", "bad_name")
    cost = db.NEW_STORE_COST_CENTS
    start_cash = db.NEW_STORE_CASH_CENTS
    if int(parent["cash_cents"]) < cost:
        raise GameError(
            f"Открытие точки стоит {cost / 100:,.0f} ₽, в кассе сети "
            f"{int(parent['cash_cents']) / 100:,.0f} ₽.".replace(",", " "),
            "not_enough_cash",
            {"required_cents": cost, "available_cents": int(parent["cash_cents"])},
        )
    day = get_day(conn)
    cfg = tier_cfg("shop")
    with db.tx(conn):
        cur = conn.execute(
            """INSERT INTO stores(name, city, tier, cash_cents, initial_cents, rent_cents, capacity, opened_day)
               VALUES (?, ?, 'shop', ?, 0, ?, ?, ?)""",
            (name, (city or "Брянск").strip(), start_cash, int(cfg["rent_cents"]), int(cfg["capacity"]), day),
        )
        new_id = int(cur.lastrowid)
        # 40 000 ₽ — капзатраты, 50 000 ₽ — оборотный капитал новой точки.
        capex = cost - start_cash
        record_op(
            conn,
            day,
            "capex",
            int(parent["id"]),
            -capex,
            f"Открытие точки «{name}»: оборудование и ремонт",
            meta={"new_store_id": new_id},
        )
        record_op(
            conn,
            day,
            "transfer_out",
            int(parent["id"]),
            -start_cash,
            f"Оборотный капитал для точки «{name}»",
            meta={"new_store_id": new_id},
        )
        record_op(
            conn,
            day,
            "transfer_in",
            new_id,
            start_cash,
            "Оборотный капитал от головного магазина",
            meta={"from_store_id": int(parent["id"])},
        )
        add_cash(conn, int(parent["id"]), -cost)
        # В новую точку сразу завозим ходовой ассортимент на часть капитала.
        starter = conn.execute(
            "SELECT * FROM products WHERE min_tier IN ('kiosk','shop') ORDER BY base_demand DESC LIMIT 8"
        ).fetchall()
        budget = int(start_cash * 0.5)
        spent = 0
        items = []
        for product in starter:
            qty = max(1, int(budget * 0.18 // int(product["cost_cents"])))
            if spent + qty * int(product["cost_cents"]) > budget:
                continue
            spent += qty * int(product["cost_cents"])
            items.append(
                {
                    "product_id": int(product["id"]),
                    "qty": qty,
                    "unit_cents": int(product["cost_cents"]),
                    "amount_cents": qty * int(product["cost_cents"]),
                }
            )
            conn.execute(
                "INSERT INTO stock(store_id, product_id, qty, price_cents) VALUES (?, ?, ?, ?)",
                (new_id, int(product["id"]), qty, int(product["price_cents"])),
            )
            conn.execute(
                "INSERT INTO demand_state(store_id, product_id, weight, updated_day, signal) VALUES (?, ?, 1.0, ?, 'стартовое значение')",
                (new_id, int(product["id"]), day),
            )
        if items:
            record_op(
                conn,
                day,
                "supply",
                new_id,
                -spent,
                "Стартовый завоз ассортимента",
                items=items,
            )
            add_cash(conn, new_id, -spent)
        add_event(
            conn,
            day,
            "store",
            f"Открыта точка «{name}» в городе {city}. Оборотный капитал: {start_cash / 100:,.0f} ₽.".replace(",", " "),
        )
    return {"store_id": new_id, "name": name, "spent_cents": cost}


def transfer(conn: sqlite3.Connection, from_id: int, to_id: int, amount_cents: int) -> Dict[str, Any]:
    if from_id == to_id:
        raise GameError("Выберите два разных магазина", "bad_transfer")
    if amount_cents <= 0:
        raise GameError("Сумма перевода должна быть больше нуля", "bad_amount")
    src = get_store(conn, from_id)
    dst = get_store(conn, to_id)
    if amount_cents > int(src["cash_cents"]):
        raise GameError(
            f"В кассе «{src['name']}» только {int(src['cash_cents']) / 100:,.0f} ₽".replace(",", " "),
            "not_enough_cash",
        )
    day = get_day(conn)
    with db.tx(conn):
        record_op(conn, day, "transfer_out", from_id, -amount_cents, f"Перевод в «{dst['name']}»")
        record_op(conn, day, "transfer_in", to_id, amount_cents, f"Перевод из «{src['name']}»")
        add_cash(conn, from_id, -amount_cents)
        add_cash(conn, to_id, amount_cents)
    return {"from_store_id": from_id, "to_store_id": to_id, "amount_cents": amount_cents}


# ---------------------------------------------------------------- правила


def add_rule(
    conn: sqlite3.Connection,
    store_id: int,
    product_id: Optional[int],
    threshold: int,
    order_qty: int,
) -> Dict[str, Any]:
    get_store(conn, store_id)
    if threshold < 0 or threshold > 100_000:
        raise GameError("Порог должен быть от 0 до 100 000 шт.", "bad_threshold")
    if order_qty < 1 or order_qty > 5000:
        raise GameError("Объём автозаказа должен быть от 1 до 5000 шт.", "bad_order_qty")
    if product_id is not None:
        product = get_product(conn, product_id)
        store = get_store(conn, store_id)
        if TIER_RANK[product["min_tier"]] > TIER_RANK[store["tier"]]:
            raise GameError("Этот товар недоступен для формата магазина", "tier_locked")
    day = get_day(conn)
    with db.tx(conn):
        cur = conn.execute(
            """INSERT INTO automation_rules(store_id, product_id, threshold, order_qty, enabled, created_day)
               VALUES (?, ?, ?, ?, 1, ?)""",
            (store_id, product_id, threshold, order_qty, day),
        )
        rule_id = int(cur.lastrowid)
    return {"rule_id": rule_id}


def toggle_rule(conn: sqlite3.Connection, rule_id: int, enabled: bool) -> Dict[str, Any]:
    row = conn.execute("SELECT * FROM automation_rules WHERE id = ?", (rule_id,)).fetchone()
    if row is None:
        raise GameError("Правило не найдено", "rule_not_found")
    with db.tx(conn):
        conn.execute("UPDATE automation_rules SET enabled = ? WHERE id = ?", (1 if enabled else 0, rule_id))
    return {"rule_id": rule_id, "enabled": enabled}


def delete_rule(conn: sqlite3.Connection, rule_id: int) -> Dict[str, Any]:
    with db.tx(conn):
        conn.execute("DELETE FROM automation_rules WHERE id = ?", (rule_id,))
    return {"deleted": rule_id}


def reset_adaptation(conn: sqlite3.Connection, store_id: Optional[int] = None) -> Dict[str, Any]:
    day = get_day(conn)
    with db.tx(conn):
        if store_id is None:
            rows = conn.execute(
                "SELECT store_id, product_id, weight FROM demand_state"
            ).fetchall()
            conn.execute(
                "UPDATE demand_state SET weight = 1.0, updated_day = ?, signal = 'сброс вручную'",
                (day,),
            )
        else:
            get_store(conn, store_id)
            rows = conn.execute(
                "SELECT store_id, product_id, weight FROM demand_state WHERE store_id = ?",
                (store_id,),
            ).fetchall()
            conn.execute(
                "UPDATE demand_state SET weight = 1.0, updated_day = ?, signal = 'сброс вручную' "
                "WHERE store_id = ?",
                (day, store_id),
            )
        for row in rows:
            conn.execute(
                """INSERT INTO adaptation_log
                   (day, store_id, product_id, old_weight, new_weight, reason, data_json)
                   VALUES (?, ?, ?, ?, 1.0, 'сброс вручную', '{}')""",
                (day, int(row["store_id"]), int(row["product_id"]), float(row["weight"])),
            )
        add_event(conn, day, "reset", "Параметры адаптации спроса сброшены к 1.0.")
    return {"reset": True, "store_id": store_id, "products": len(rows)}


# ---------------------------------------------------------------- чтение


def product_catalog(conn: sqlite3.Connection, tier: str) -> List[Dict[str, Any]]:
    rows = conn.execute("SELECT * FROM products WHERE is_active = 1 ORDER BY id").fetchall()
    rank = TIER_RANK[tier]
    return [
        {
            "id": int(r["id"]),
            "sku": r["sku"],
            "name": r["name"],
            "category": r["category"],
            "emoji": r["emoji"],
            "cost_cents": int(r["cost_cents"]),
            "price_cents": int(r["price_cents"]),
            "base_demand": float(r["base_demand"]),
            "min_tier": r["min_tier"],
            "available": TIER_RANK[r["min_tier"]] <= rank,
        }
        for r in rows
    ]


def store_view(conn: sqlite3.Connection, store: sqlite3.Row) -> Dict[str, Any]:
    store_id = int(store["id"])
    cfg = tier_cfg(store["tier"])
    stock_rows = conn.execute(
        """SELECT s.qty, s.price_cents AS sale_price,
                  p.id AS product_id, p.name, p.emoji, p.category, p.cost_cents, p.base_demand,
                  COALESCE(d.weight, 1.0) AS weight, COALESCE(d.signal, '') AS signal
           FROM stock s
           JOIN products p ON p.id = s.product_id
           LEFT JOIN demand_state d ON d.store_id = s.store_id AND d.product_id = s.product_id
           WHERE s.store_id = ?
           ORDER BY p.id""",
        (store_id,),
    ).fetchall()
    stock = []
    for r in stock_rows:
        price = int(r["sale_price"])
        stock.append(
            {
                "product_id": int(r["product_id"]),
                "name": r["name"],
                "emoji": r["emoji"],
                "category": r["category"],
                "qty": int(r["qty"]),
                "price_cents": price,
                "cost_cents": int(r["cost_cents"]),
                "margin_cents": price - int(r["cost_cents"]),
                "margin_pct": round((price - int(r["cost_cents"])) / price * 100, 1) if price else 0,
                "weight": float(r["weight"]),
                "signal": r["signal"],
                "low": int(r["qty"]) <= 5,
            }
        )
    used = sum(item["qty"] for item in stock)
    today = conn.execute(
        "SELECT * FROM day_stats WHERE store_id = ? ORDER BY day DESC LIMIT 1", (store_id,)
    ).fetchone()
    series = conn.execute(
        """SELECT day, revenue_cents, units_sold, lost_units, customers, cogs_cents
           FROM day_stats WHERE store_id = ? ORDER BY day DESC LIMIT 14""",
        (store_id,),
    ).fetchall()

    next_tier = cfg["upgrade_to"]
    upgrade = None
    if next_tier:
        next_cfg = tier_cfg(next_tier)
        cost = int(cfg["upgrade_cost_cents"])
        upgrade = {
            "to": next_tier,
            "to_label": next_cfg["label"],
            "cost_cents": cost,
            "can_afford": int(store["cash_cents"]) >= cost,
            "new_capacity": int(next_cfg["capacity"]),
            "new_rent_cents": int(next_cfg["rent_cents"]),
            "new_demand_mult": float(next_cfg["demand_mult"]),
            "unlock_products": conn.execute(
                "SELECT COUNT(*) AS n FROM products WHERE min_tier = ? AND is_active = 1", (next_tier,)
            ).fetchone()["n"],
        }

    return {
        "id": store_id,
        "name": store["name"],
        "city": store["city"],
        "tier": store["tier"],
        "tier_label": cfg["label"],
        "cash_cents": int(store["cash_cents"]),
        "rent_cents": int(store["rent_cents"]),
        "capacity": int(store["capacity"]),
        "used_capacity": used,
        "demand_mult": float(cfg["demand_mult"]),
        "opened_day": int(store["opened_day"]),
        "stock": stock,
        "today": dict(today) if today else None,
        "series": [dict(r) for r in reversed(series)],
        "upgrade": upgrade,
    }


def get_state(conn: sqlite3.Connection) -> Dict[str, Any]:
    day = get_day(conn)
    stores = conn.execute("SELECT * FROM stores WHERE is_active = 1 ORDER BY id").fetchall()
    store_views = [store_view(conn, s) for s in stores]

    pocket = conn.execute(
        "SELECT COALESCE(SUM(-amount_cents), 0) AS n FROM operations WHERE type = 'withdraw'"
    ).fetchone()["n"]

    revenue_total = conn.execute(
        "SELECT COALESCE(SUM(revenue_cents), 0) AS n FROM day_stats"
    ).fetchone()["n"]
    revenue_today = conn.execute(
        "SELECT COALESCE(SUM(revenue_cents), 0) AS n FROM day_stats WHERE day = ?", (day,)
    ).fetchone()["n"]
    lost_today = conn.execute(
        "SELECT COALESCE(SUM(lost_units), 0) AS n FROM day_stats WHERE day = ?", (day,)
    ).fetchone()["n"]

    rules = conn.execute(
        """SELECT r.*, p.name AS product_name, p.emoji AS product_emoji, s.name AS store_name
           FROM automation_rules r
           LEFT JOIN products p ON p.id = r.product_id
           JOIN stores s ON s.id = r.store_id
           ORDER BY r.id DESC"""
    ).fetchall()

    events = conn.execute("SELECT * FROM events ORDER BY id DESC LIMIT 14").fetchall()

    adapt = conn.execute(
        """SELECT a.*, p.name, p.emoji, s.name AS store_name
           FROM adaptation_log a
           JOIN products p ON p.id = a.product_id
           JOIN stores s ON s.id = a.store_id
           ORDER BY a.id DESC LIMIT 20"""
    ).fetchall()

    chain_store = next((s for s in stores if s["tier"] == "chain"), None)
    can_open_store = chain_store is not None

    return {
        "day": day,
        "seed": db.get_meta(conn, "seed", ""),
        "pocket_cents": int(pocket),
        "revenue_total_cents": int(revenue_total),
        "revenue_today_cents": int(revenue_today),
        "lost_today": int(lost_today),
        "cash_total_cents": sum(int(s["cash_cents"]) for s in stores),
        "stores": store_views,
        "rules": [dict(r) for r in rules],
        "events": [dict(r) for r in events],
        "adaptation_log": [dict(r) for r in adapt],
        "can_open_store": can_open_store,
        "new_store_cost_cents": db.NEW_STORE_COST_CENTS,
        "tiers": {
            key: {
                "label": val["label"],
                "rent_cents": val["rent_cents"],
                "capacity": val["capacity"],
                "demand_mult": val["demand_mult"],
                "upgrade_cost_cents": val["upgrade_cost_cents"],
                "upgrade_to": val["upgrade_to"],
            }
            for key, val in db.TIERS.items()
        },
    }
