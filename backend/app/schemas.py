"""Pydantic-схемы запросов API."""

from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field


class SupplyItemIn(BaseModel):
    product_id: int = Field(gt=0)
    qty: int = Field(gt=0, le=5000)


class SupplyIn(BaseModel):
    store_id: int = Field(gt=0)
    items: List[SupplyItemIn] = Field(min_length=1)


class WithdrawIn(BaseModel):
    amount_cents: int = Field(gt=0, le=100_000_000)


class PriceIn(BaseModel):
    price_cents: int = Field(gt=0, le=10_000_000)


class RuleIn(BaseModel):
    store_id: int = Field(gt=0)
    product_id: Optional[int] = None
    threshold: int = Field(ge=0, le=100_000)
    order_qty: int = Field(ge=1, le=5000)


class RuleToggleIn(BaseModel):
    enabled: bool


class DaysIn(BaseModel):
    days: int = Field(default=1, ge=1, le=120)


class StoreIn(BaseModel):
    name: str = Field(min_length=2, max_length=40)
    city: str = Field(default="Брянск", min_length=2, max_length=40)


class TransferIn(BaseModel):
    from_store_id: int = Field(gt=0)
    to_store_id: int = Field(gt=0)
    amount_cents: int = Field(gt=0, le=100_000_000)


class ResetAdaptationIn(BaseModel):
    store_id: Optional[int] = None
