"""Правила автоматизации закупок."""

from __future__ import annotations

import sqlite3
from typing import Any, Dict

from fastapi import APIRouter, Depends

from .. import engine
from ..deps import get_db
from ..schemas import RuleIn, RuleToggleIn

router = APIRouter(prefix="/api", tags=["automation"])


@router.post("/rules")
def create_rule(payload: RuleIn, conn: sqlite3.Connection = Depends(get_db)) -> Dict[str, Any]:
    result = engine.add_rule(
        conn, payload.store_id, payload.product_id, payload.threshold, payload.order_qty
    )
    result["state"] = engine.get_state(conn)
    return result


@router.patch("/rules/{rule_id}")
def toggle_rule(
    rule_id: int, payload: RuleToggleIn, conn: sqlite3.Connection = Depends(get_db)
) -> Dict[str, Any]:
    result = engine.toggle_rule(conn, rule_id, payload.enabled)
    result["state"] = engine.get_state(conn)
    return result


@router.delete("/rules/{rule_id}")
def delete_rule(rule_id: int, conn: sqlite3.Connection = Depends(get_db)) -> Dict[str, Any]:
    result = engine.delete_rule(conn, rule_id)
    result["state"] = engine.get_state(conn)
    return result
