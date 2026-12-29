"""Игровые действия: день, закупка, изъятие, расширение, переводы, сброс."""

from __future__ import annotations

import sqlite3
from typing import Any, Dict

from fastapi import APIRouter, Depends

from .. import db, engine
from ..deps import get_db
from ..schemas import DaysIn, PriceIn, ResetAdaptationIn, StoreIn, SupplyIn, TransferIn, WithdrawIn

router = APIRouter(prefix="/api", tags=["game"])


@router.get("/state")
def state(conn: sqlite3.Connection = Depends(get_db)) -> Dict[str, Any]:
    return engine.get_state(conn)


@router.post("/day/advance")
def advance(payload: DaysIn, conn: sqlite3.Connection = Depends(get_db)) -> Dict[str, Any]:
    result = engine.advance_days(conn, payload.days)
    result["state"] = engine.get_state(conn)
    return result


@router.post("/supply")
def supply(payload: SupplyIn, conn: sqlite3.Connection = Depends(get_db)) -> Dict[str, Any]:
    result = engine.supply(conn, payload.store_id, [i.model_dump() for i in payload.items])
    result["state"] = engine.get_state(conn)
    return result


@router.post("/stores/{store_id}/withdraw")
def withdraw(
    store_id: int, payload: WithdrawIn, conn: sqlite3.Connection = Depends(get_db)
) -> Dict[str, Any]:
    result = engine.withdraw(conn, store_id, payload.amount_cents)
    result["state"] = engine.get_state(conn)
    return result


@router.post("/stores/{store_id}/upgrade")
def upgrade(store_id: int, conn: sqlite3.Connection = Depends(get_db)) -> Dict[str, Any]:
    result = engine.upgrade_store(conn, store_id)
    result["state"] = engine.get_state(conn)
    return result


@router.post("/stores")
def create_store(payload: StoreIn, conn: sqlite3.Connection = Depends(get_db)) -> Dict[str, Any]:
    result = engine.create_store(conn, payload.name, payload.city)
    result["state"] = engine.get_state(conn)
    return result


@router.post("/stores/{store_id}/stock/{product_id}/price")
def set_price(
    store_id: int,
    product_id: int,
    payload: PriceIn,
    conn: sqlite3.Connection = Depends(get_db),
) -> Dict[str, Any]:
    result = engine.set_price(conn, store_id, product_id, payload.price_cents)
    result["state"] = engine.get_state(conn)
    return result


@router.post("/transfer")
def transfer(payload: TransferIn, conn: sqlite3.Connection = Depends(get_db)) -> Dict[str, Any]:
    result = engine.transfer(conn, payload.from_store_id, payload.to_store_id, payload.amount_cents)
    result["state"] = engine.get_state(conn)
    return result


@router.post("/adaptation/reset")
def reset_adaptation(
    payload: ResetAdaptationIn, conn: sqlite3.Connection = Depends(get_db)
) -> Dict[str, Any]:
    result = engine.reset_adaptation(conn, payload.store_id)
    result["state"] = engine.get_state(conn)
    return result


@router.post("/game/reset")
def reset_game(conn: sqlite3.Connection = Depends(get_db)) -> Dict[str, Any]:
    db.seed(conn)
    return {"reset": True, "state": engine.get_state(conn)}
