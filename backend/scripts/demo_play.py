"""Демо-прогон: играет сам, чтобы получить «живое» состояние для скриншотов.

Запуск (из backend/):

    LAREK_DB=data/demo.db .venv/bin/python scripts/demo_play.py

Скрипт не подменяет данные: он делает те же действия, что игрок — закупки,
правила автозаказа, закрытие дней и расширение. Сид детерминированный,
поэтому результат воспроизводим.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import db, engine  # noqa: E402

TARGET_DAYS = 90


def available_products(conn, tier):
    return [p for p in engine.product_catalog(conn, tier) if p["available"]]


def rules_for(conn, store_id):
    return {r["product_id"] for r in conn.execute(
        "SELECT product_id FROM automation_rules WHERE store_id = ?", (store_id,)
    ).fetchall()}


def ensure_rules(conn, store_id, products):
    existing = rules_for(conn, store_id)
    state = engine.get_state(conn)
    store = next(s for s in state["stores"] if s["id"] == store_id)
    mult = store["demand_mult"]
    for product in products:
        daily = product["base_demand"] * mult
        threshold = max(8, round(daily * 1.2))
        order_qty = max(16, round(daily * 6))
        if product["id"] in existing:
            conn.execute(
                "UPDATE automation_rules SET threshold = ?, order_qty = ? "
                "WHERE store_id = ? AND product_id = ?",
                (threshold, order_qty, store_id, product["id"]),
            )
        else:
            engine.add_rule(conn, store_id, product["id"], threshold, order_qty)


def top_up(conn, store_id, products, days=4):
    state = engine.get_state(conn)
    store = next(s for s in state["stores"] if s["id"] == store_id)
    mult = store["demand_mult"]
    stock = {item["product_id"]: item for item in store["stock"]}
    free = store["capacity"] - store["used_capacity"]
    cash = store["cash_cents"] - 100_000  # резерв на доставку

    items = []
    for product in sorted(products, key=lambda p: -p["base_demand"]):
        have = stock.get(product["id"], {}).get("qty", 0)
        need = round(product["base_demand"] * mult * days) - have
        if need <= 0:
            continue
        need = min(need, free)
        affordable = cash // product["cost_cents"]
        need = min(need, affordable)
        if need <= 0:
            break
        items.append({"product_id": product["id"], "qty": need})
        free -= need
        cash -= need * product["cost_cents"]

    if not items:
        return 0
    try:
        result = engine.supply(conn, store_id, items)
        return result["qty"]
    except engine.GameError:
        return 0


def main() -> None:
    with db.get_conn() as conn:
        db.init_db(conn)
        state = engine.get_state(conn)
        store_id = state["stores"][0]["id"]
        tier = "kiosk"
        ensure_rules(conn, store_id, available_products(conn, tier))
        top_up(conn, store_id, available_products(conn, tier))

        while engine.get_day(conn) < TARGET_DAYS:
            engine.advance_days(conn, 1)
            state = engine.get_state(conn)
            store = next(s for s in state["stores"] if s["id"] == store_id)

            if store["tier"] == "kiosk" and store["cash_cents"] >= 5_500_000:
                engine.upgrade_store(conn, store_id)
                ensure_rules(conn, store_id, available_products(conn, "shop"))
                top_up(conn, store_id, available_products(conn, "shop"))
            elif store["tier"] == "shop" and store["cash_cents"] >= 14_500_000:
                engine.upgrade_store(conn, store_id)
                ensure_rules(conn, store_id, available_products(conn, "chain"))
                top_up(conn, store_id, available_products(conn, "chain"))
            elif store["tier"] == "chain" and state["can_open_store"] and store["cash_cents"] >= 10_000_000:
                if len(state["stores"]) == 1:
                    created = engine.create_store(conn, "У дома", "Тула")
                    new_id = created["store_id"]
                    ensure_rules(conn, new_id, available_products(conn, "shop"))
                    top_up(conn, new_id, available_products(conn, "shop"))
                else:
                    for other in state["stores"]:
                        if other["id"] != store_id:
                            top_up(conn, other["id"], available_products(conn, other["tier"]), days=2)
            elif store["tier"] == "chain" and engine.get_day(conn) % 12 == 0:
                for other in state["stores"]:
                    top_up(conn, other["id"], available_products(conn, other["tier"]), days=2)

        # Владелец забирает часть прибыли — это отдельный поток, не деньги магазина.
        # Утренняя поставка перед скриншотами: полки должны быть заполнены.
        for store in engine.get_state(conn)["stores"]:
            top_up(conn, store["id"], available_products(conn, store["tier"]), days=4)

        final = engine.get_state(conn)
        main_store = next((s for s in final["stores"] if s["tier"] == "chain"), None)
        if main_store and main_store["cash_cents"] > 20_000_000:
            engine.withdraw(conn, main_store["id"], 5_000_000)
        final = engine.get_state(conn)
        print(f"День: {final['day']}")
        for store in final["stores"]:
            print(
                f"  {store['name']}: {store['tier_label']}, касса {store['cash_cents'] / 100:.0f} ₽, "
                f"склад {store['used_capacity']}/{store['capacity']}"
            )
        print(f"  В кармане: {final['pocket_cents'] / 100:.0f} ₽")
        print(f"  Выручка всего: {final['revenue_total_cents'] / 100:.0f} ₽")


if __name__ == "__main__":
    main()
