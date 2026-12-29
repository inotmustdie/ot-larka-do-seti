"""Общие зависимости FastAPI."""

from __future__ import annotations

import sqlite3
from typing import Iterator

from . import db


def get_db() -> Iterator[sqlite3.Connection]:
    with db.get_conn() as conn:
        yield conn
