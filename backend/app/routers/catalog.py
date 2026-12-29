"""Каталог, остатки и журнал операций (таблицы с поиском и фильтрами)."""

from __future__ import annotations

import sqlite3
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Query

from .. import engine
from ..deps import get_db

router = APIRouter(prefix="/api", tags=["tables"])

SORT_FIELDS = {
    "id": "o.id",
    "day": "o.day",
    "amount": "o.amount_cents",
    "type": "o.type",
}


@router.get("/catalog")
def catalog(store_id: Optional[int] = None, conn: sqlite3.Connection = Depends(get_db)) -> Dict[str, Any]:
    store = engine.get_store(conn, store_id) if store_id else None
    tier = store["tier"] if store else "chain"
    rank = engine.TIER_RANK[tier]
    rows = conn.execute(
        """SELECT p.*, COALESCE(s.qty, 0) AS qty, s.price_cents AS sale_price
           FROM products p
           LEFT JOIN stock s ON s.product_id = p.id AND s.store_id = ?
           WHERE p.is_active = 1
           ORDER BY p.category, p.id""",
        (store_id or 0,),
    ).fetchall()
    items = []
    for r in rows:
        items.append(
            {
                "id": int(r["id"]),
                "sku": r["sku"],
                "name": r["name"],
                "category": r["category"],
                "emoji": r["emoji"],
                "cost_cents": int(r["cost_cents"]),
                "price_cents": int(r["sale_price"] or r["price_cents"]),
                "base_price_cents": int(r["price_cents"]),
                "base_demand": float(r["base_demand"]),
                "min_tier": r["min_tier"],
                "available": engine.TIER_RANK[r["min_tier"]] <= rank,
                "qty": int(r["qty"]),
            }
        )
    return {
        "tier": tier,
        "items": items,
        "categories": sorted({i["category"] for i in items}),
        "delivery_fee_cents": engine.DELIVERY_FEE_CENTS,
        "free_delivery_from_cents": engine.FREE_DELIVERY_FROM_CENTS,
        "chain_discount": engine.CHAIN_DISCOUNT,
    }


@router.get("/operations")
def operations(
    store_id: Optional[int] = None,
    types: Optional[str] = Query(default=None, description="Типы через запятую"),
    q: Optional[str] = None,
    day_from: Optional[int] = None,
    day_to: Optional[int] = None,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=25, ge=5, le=200),
    sort: str = "id",
    order: str = "desc",
    conn: sqlite3.Connection = Depends(get_db),
) -> Dict[str, Any]:
    where: List[str] = ["1 = 1"]
    params: List[Any] = []

    if store_id:
        where.append("o.store_id = ?")
        params.append(store_id)
    if types:
        parts = [t.strip() for t in types.split(",") if t.strip()]
        if parts:
            where.append("o.type IN (%s)" % ",".join("?" for _ in parts))
            params.extend(parts)
    if day_from is not None:
        where.append("o.day >= ?")
        params.append(day_from)
    if day_to is not None:
        where.append("o.day <= ?")
        params.append(day_to)
    if q:
        like = f"%{q.strip()}%"
        where.append(
            "(o.note LIKE ? OR s.name LIKE ? OR EXISTS ("
            "  SELECT 1 FROM operation_items oi JOIN products p ON p.id = oi.product_id"
            "  WHERE oi.operation_id = o.id AND p.name LIKE ?))"
        )
        params.extend([like, like, like])

    where_sql = " AND ".join(where)
    sort_sql = SORT_FIELDS.get(sort, "o.id")
    order_sql = "ASC" if str(order).lower() == "asc" else "DESC"

    base = f"FROM operations o LEFT JOIN stores s ON s.id = o.store_id WHERE {where_sql}"
    total = conn.execute(f"SELECT COUNT(*) AS n {base}", params).fetchone()["n"]
    net = conn.execute(f"SELECT COALESCE(SUM(o.amount_cents), 0) AS n {base}", params).fetchone()["n"]

    offset = (page - 1) * limit
    rows = conn.execute(
        f"SELECT o.*, s.name AS store_name {base} ORDER BY {sort_sql} {order_sql} LIMIT ? OFFSET ?",
        [*params, limit, offset],
    ).fetchall()

    ids = [int(r["id"]) for r in rows]
    items_by_op: Dict[int, List[Dict[str, Any]]] = {i: [] for i in ids}
    if ids:
        placeholders = ",".join("?" for _ in ids)
        item_rows = conn.execute(
            f"""SELECT oi.*, p.name, p.emoji
                FROM operation_items oi JOIN products p ON p.id = oi.product_id
                WHERE oi.operation_id IN ({placeholders})
                ORDER BY oi.id""",
            ids,
        ).fetchall()
        for ir in item_rows:
            items_by_op[int(ir["operation_id"])].append(
                {
                    "product_id": int(ir["product_id"]),
                    "name": ir["name"],
                    "emoji": ir["emoji"],
                    "qty": int(ir["qty"]),
                    "unit_cents": int(ir["unit_cents"]),
                    "amount_cents": int(ir["amount_cents"]),
                }
            )

    result = []
    for r in rows:
        result.append(
            {
                "id": int(r["id"]),
                "day": int(r["day"]),
                "ts": r["ts"],
                "type": r["type"],
                "store_id": r["store_id"],
                "store_name": r["store_name"] or "—",
                "amount_cents": int(r["amount_cents"]),
                "note": r["note"],
                "items": items_by_op.get(int(r["id"]), []),
            }
        )

    return {
        "items": result,
        "total": int(total),
        "net_cents": int(net),
        "page": page,
        "limit": limit,
        "pages": max(1, (int(total) + limit - 1) // limit),
    }
