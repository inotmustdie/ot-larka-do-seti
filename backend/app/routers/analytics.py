"""Аналитика: итоги, топ товаров, серия по дням и сверка журнала."""

from __future__ import annotations

import sqlite3
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends

from .. import engine
from ..deps import get_db

router = APIRouter(prefix="/api/analytics", tags=["analytics"])

FLOW_LABELS = {
    "opening": "Стартовый остаток",
    "sale": "Продажи",
    "supply": "Закупки",
    "auto_supply": "Автозакупки",
    "rent": "Аренда",
    "capex": "Расширение и оборудование",
    "withdraw": "Изъято владельцем",
    "transfer_in": "Переводы полученные",
    "transfer_out": "Переводы отправленные",
    "adjust": "Корректировки",
}


@router.get("/summary")
def summary(
    store_id: Optional[int] = None, conn: sqlite3.Connection = Depends(get_db)
) -> Dict[str, Any]:
    where = "WHERE store_id = ?" if store_id else ""
    params: List[Any] = [store_id] if store_id else []

    totals_row = conn.execute(
        f"""SELECT COALESCE(SUM(revenue_cents),0) AS revenue,
                   COALESCE(SUM(cogs_cents),0) AS cogs,
                   COALESCE(SUM(units_sold),0) AS units,
                   COALESCE(SUM(lost_units),0) AS lost,
                   COUNT(DISTINCT day) AS days
            FROM day_stats {where}""",
        params,
    ).fetchone()

    op_where = "WHERE store_id = ?" if store_id else ""
    op_row = conn.execute(
        f"""SELECT
              COALESCE(SUM(CASE WHEN type = 'rent' THEN -amount_cents END), 0) AS rent,
              COALESCE(SUM(CASE WHEN type IN ('supply','auto_supply') THEN -amount_cents END), 0) AS supplies,
              COALESCE(SUM(CASE WHEN type = 'capex' THEN -amount_cents END), 0) AS capex,
              COALESCE(SUM(CASE WHEN type = 'withdraw' THEN -amount_cents END), 0) AS withdrawn
            FROM operations {op_where}""",
        params,
    ).fetchone()

    revenue = int(totals_row["revenue"])
    cogs = int(totals_row["cogs"])
    rent = int(op_row["rent"])

    series_rows = conn.execute(
        f"""SELECT day,
                   SUM(revenue_cents) AS revenue_cents,
                   SUM(cogs_cents) AS cogs_cents,
                   SUM(units_sold) AS units_sold,
                   SUM(lost_units) AS lost_units,
                   SUM(customers) AS customers
            FROM day_stats {where}
            GROUP BY day ORDER BY day DESC LIMIT 30""",
        params,
    ).fetchall()

    top_rows = conn.execute(
        f"""SELECT p.name, p.emoji, p.category,
                   SUM(oi.qty) AS qty,
                   SUM(oi.amount_cents) AS revenue_cents,
                   SUM(oi.qty * p.cost_cents) AS cost_cents
            FROM operation_items oi
            JOIN operations o ON o.id = oi.operation_id
            JOIN products p ON p.id = oi.product_id
            WHERE o.type = 'sale' {"AND o.store_id = ?" if store_id else ""}
            GROUP BY p.id ORDER BY revenue_cents DESC LIMIT 8""",
        params,
    ).fetchall()

    day_now = engine.get_day(conn)
    dead_rows = conn.execute(
        f"""SELECT s.store_id, st.name AS store_name, p.name, p.emoji, s.qty, s.price_cents
            FROM stock s
            JOIN products p ON p.id = s.product_id
            JOIN stores st ON st.id = s.store_id
            WHERE s.qty >= 5
              AND NOT EXISTS (
                SELECT 1 FROM operation_items oi
                JOIN operations o ON o.id = oi.operation_id
                WHERE o.type = 'sale' AND oi.product_id = s.product_id
                  AND o.store_id = s.store_id AND o.day > ?)
              {"AND s.store_id = ?" if store_id else ""}
            ORDER BY s.qty DESC LIMIT 8""",
        [day_now - 7] + ([store_id] if store_id else []),
    ).fetchall()

    cash_total = conn.execute(
        f"SELECT COALESCE(SUM(cash_cents),0) AS n FROM stores WHERE is_active = 1"
        + (" AND id = ?" if store_id else ""),
        params,
    ).fetchone()["n"]

    return {
        "totals": {
            "revenue_cents": revenue,
            "cogs_cents": cogs,
            "gross_cents": revenue - cogs,
            "rent_cents": rent,
            "operating_result_cents": revenue - cogs - rent,
            "supplies_cents": int(op_row["supplies"]),
            "capex_cents": int(op_row["capex"]),
            "withdrawn_cents": int(op_row["withdrawn"]),
            "pocket_cents": int(op_row["withdrawn"]),
            "units_sold": int(totals_row["units"]),
            "lost_units": int(totals_row["lost"]),
            "days_played": int(totals_row["days"]),
            "cash_total_cents": int(cash_total),
        },
        "series": [
            {
                "day": int(r["day"]),
                "revenue_cents": int(r["revenue_cents"]),
                "cogs_cents": int(r["cogs_cents"]),
                "units_sold": int(r["units_sold"]),
                "lost_units": int(r["lost_units"]),
                "customers": int(r["customers"]),
            }
            for r in reversed(series_rows)
        ],
        "top_products": [
            {
                "name": r["name"],
                "emoji": r["emoji"],
                "category": r["category"],
                "qty": int(r["qty"]),
                "revenue_cents": int(r["revenue_cents"]),
                "profit_cents": int(r["revenue_cents"]) - int(r["cost_cents"]),
            }
            for r in top_rows
        ],
        "dead_stock": [
            {
                "store_id": int(r["store_id"]),
                "store_name": r["store_name"],
                "name": r["name"],
                "emoji": r["emoji"],
                "qty": int(r["qty"]),
                "price_cents": int(r["price_cents"]),
            }
            for r in dead_rows
        ],
    }


@router.get("/reconcile")
def reconcile(
    store_id: Optional[int] = None, conn: sqlite3.Connection = Depends(get_db)
) -> Dict[str, Any]:
    """Сверка: пересчитывает деньги и остатки из журнала и сравнивает с кэшем."""
    if store_id:
        stores = [engine.get_store(conn, store_id)]
    else:
        stores = conn.execute("SELECT * FROM stores WHERE is_active = 1 ORDER BY id").fetchall()

    result = []
    all_ok = True
    for store in stores:
        sid = int(store["id"])
        flow_rows = conn.execute(
            """SELECT type, COALESCE(SUM(amount_cents), 0) AS amount
               FROM operations WHERE store_id = ? GROUP BY type""",
            (sid,),
        ).fetchall()
        flows = {r["type"]: int(r["amount"]) for r in flow_rows}
        computed = int(store["initial_cents"]) + sum(flows.values())
        actual = int(store["cash_cents"])
        diff = actual - computed

        ledger_rows = conn.execute(
            """SELECT oi.product_id,
                      SUM(CASE WHEN o.type IN ('opening','supply','auto_supply')
                               THEN oi.qty ELSE -oi.qty END) AS qty
               FROM operation_items oi
               JOIN operations o ON o.id = oi.operation_id
               WHERE o.store_id = ?
               GROUP BY oi.product_id""",
            (sid,),
        ).fetchall()
        ledger = {int(r["product_id"]): int(r["qty"]) for r in ledger_rows}

        stock_rows = conn.execute(
            "SELECT product_id, qty FROM stock WHERE store_id = ?", (sid,)
        ).fetchall()
        actual_stock = {int(r["product_id"]): int(r["qty"]) for r in stock_rows}

        product_names = {
            int(r["id"]): r["name"]
            for r in conn.execute("SELECT id, name FROM products").fetchall()
        }

        mismatches = []
        for pid in sorted(set(ledger) | set(actual_stock)):
            expected = ledger.get(pid, 0)
            fact = actual_stock.get(pid, 0)
            if expected != fact:
                mismatches.append(
                    {
                        "product_id": pid,
                        "name": product_names.get(pid, f"#{pid}"),
                        "ledger_qty": expected,
                        "stock_qty": fact,
                        "diff": fact - expected,
                    }
                )

        ok = diff == 0 and not mismatches
        all_ok = all_ok and ok
        result.append(
            {
                "store_id": sid,
                "store_name": store["name"],
                "initial_cents": int(store["initial_cents"]),
                "flows": [
                    {
                        "type": key,
                        "label": FLOW_LABELS.get(key, key),
                        "amount_cents": value,
                    }
                    for key, value in sorted(flows.items(), key=lambda kv: -abs(kv[1]))
                ],
                "computed_cash_cents": computed,
                "stored_cash_cents": actual,
                "cash_diff_cents": diff,
                "stock_mismatches": mismatches,
                "ok": ok,
            }
        )

    return {"ok": all_ok, "stores": result}
