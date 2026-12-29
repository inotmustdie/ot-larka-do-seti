"""SQLite-слой: схема, подключение, начальные данные.

Деньги везде хранятся в копейках (int). Это осознанное решение: float для
денег даёт расхождения при сверке итогов, а задание требует, чтобы итоги
сходились с записями в журнале.
"""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB = BASE_DIR / "data" / "larek.db"

SCHEMA_VERSION = "1"

SCHEMA = """
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS stores (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT    NOT NULL,
    city         TEXT    NOT NULL,
    tier         TEXT    NOT NULL CHECK (tier IN ('kiosk', 'shop', 'chain')),
    cash_cents   INTEGER NOT NULL,
    initial_cents INTEGER NOT NULL,
    rent_cents   INTEGER NOT NULL,
    capacity     INTEGER NOT NULL,
    opened_day   INTEGER NOT NULL,
    is_active    INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS products (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    sku         TEXT    NOT NULL UNIQUE,
    name        TEXT    NOT NULL,
    category    TEXT    NOT NULL,
    emoji       TEXT    NOT NULL DEFAULT '📦',
    cost_cents  INTEGER NOT NULL,
    price_cents INTEGER NOT NULL,
    base_demand REAL    NOT NULL,
    min_tier    TEXT    NOT NULL DEFAULT 'kiosk',
    is_active   INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS stock (
    store_id    INTEGER NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
    product_id  INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    qty         INTEGER NOT NULL DEFAULT 0 CHECK (qty >= 0),
    price_cents INTEGER NOT NULL,
    PRIMARY KEY (store_id, product_id)
);

-- Журнал операций. amount_cents — знаковое изменение денег магазина:
-- продажа +, закупка/аренда/изъятие/капитальные расходы -.
CREATE TABLE IF NOT EXISTS operations (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    day          INTEGER NOT NULL,
    ts           TEXT    NOT NULL,
    type         TEXT    NOT NULL,
    store_id     INTEGER REFERENCES stores(id) ON DELETE SET NULL,
    amount_cents INTEGER NOT NULL,
    note         TEXT    NOT NULL DEFAULT '',
    meta_json    TEXT    NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS operation_items (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    operation_id INTEGER NOT NULL REFERENCES operations(id) ON DELETE CASCADE,
    product_id   INTEGER NOT NULL REFERENCES products(id),
    qty          INTEGER NOT NULL,
    unit_cents   INTEGER NOT NULL,
    amount_cents INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS automation_rules (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    store_id           INTEGER NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
    product_id         INTEGER REFERENCES products(id) ON DELETE CASCADE,
    threshold          INTEGER NOT NULL,
    order_qty          INTEGER NOT NULL,
    enabled            INTEGER NOT NULL DEFAULT 1,
    created_day        INTEGER NOT NULL,
    last_triggered_day INTEGER,
    triggers           INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS demand_state (
    store_id   INTEGER NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    weight     REAL    NOT NULL DEFAULT 1.0,
    updated_day INTEGER NOT NULL DEFAULT 0,
    signal     TEXT    NOT NULL DEFAULT '',
    PRIMARY KEY (store_id, product_id)
);

CREATE TABLE IF NOT EXISTS adaptation_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    day        INTEGER NOT NULL,
    store_id   INTEGER NOT NULL,
    product_id INTEGER NOT NULL,
    old_weight REAL    NOT NULL,
    new_weight REAL    NOT NULL,
    reason     TEXT    NOT NULL,
    data_json  TEXT    NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS day_stats (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    day           INTEGER NOT NULL,
    store_id      INTEGER NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
    revenue_cents INTEGER NOT NULL,
    cogs_cents    INTEGER NOT NULL,
    units_sold    INTEGER NOT NULL,
    lost_units    INTEGER NOT NULL,
    customers     INTEGER NOT NULL,
    UNIQUE (day, store_id)
);

CREATE TABLE IF NOT EXISTS events (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    day     INTEGER NOT NULL,
    kind    TEXT    NOT NULL,
    message TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ops_day ON operations(day);
CREATE INDEX IF NOT EXISTS idx_ops_store ON operations(store_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_ops_type ON operations(type);
CREATE INDEX IF NOT EXISTS idx_items_product ON operation_items(product_id);
CREATE INDEX IF NOT EXISTS idx_events_id ON events(id DESC);
CREATE INDEX IF NOT EXISTS idx_adapt ON adaptation_log(id DESC);
"""

# (sku, name, category, emoji, cost, price, base_demand, min_tier)
PRODUCTS = [
    ("MILK",    "Молоко 3,2%",            "Молочное",  "🥛", 5200,  7900, 18, "kiosk"),
    ("BREAD",   "Хлеб «Нарезной»",        "Хлеб",      "🍞", 2800,  4500, 24, "kiosk"),
    ("WATER",   "Вода питьевая 0,5 л",    "Напитки",   "💧", 1500,  2900, 30, "kiosk"),
    ("CHOC",    "Шоколадный батончик",    "Снеки",     "🍫", 3200,  5900, 15, "kiosk"),
    ("EGGS",    "Яйца С1, 10 шт",         "Молочное",  "🥚", 7500, 10900, 12, "kiosk"),
    ("TEA",     "Чай в пакетиках",        "Бакалея",   "🍵", 4800,  8500,  9, "kiosk"),
    ("CHEESE",  "Сыр «Российский»",       "Молочное",  "🧀", 18000, 26900, 6, "shop"),
    ("SAUSAGE", "Колбаса варёная",        "Мясо",      "🥓", 22000, 31900, 6, "shop"),
    ("COFFEE",  "Кофе молотый 250 г",     "Бакалея",   "☕", 32000, 49900, 5, "shop"),
    ("JUICE",   "Сок апельсиновый 1 л",   "Напитки",   "🧃", 6500, 10900, 12, "shop"),
    ("COOKIES", "Печенье овсяное",        "Снеки",     "🍪", 4200,  7500,  9, "shop"),
    ("SOAP",    "Средство для посуды",    "Хозтовары", "🧴", 8900, 14900,  6, "shop"),
    ("SALMON",  "Лосось слабосолёный",    "Мясо",      "🐟", 42000, 69900, 3, "chain"),
    ("ICE",     "Мороженое пломбир",      "Заморозка", "🍦", 5600,  9900,  9, "chain"),
    ("PIZZA",   "Пицца замороженная",     "Заморозка", "🍕", 15900, 24900, 6, "chain"),
    ("OIL",     "Масло оливковое",        "Бакалея",   "🫒", 55000, 84900, 3, "chain"),
    ("SHAMPOO", "Шампунь",                "Косметика", "🧼", 21000, 34900, 6, "chain"),
    ("CAT",     "Корм для кошек",         "Хозтовары", "🐱", 9800,  16900, 5, "chain"),
]

TIERS = {
    "kiosk": {
        "label": "Ларёк",
        "rent_cents": 250_00,
        "capacity": 300,
        "demand_mult": 1.0,
        "upgrade_cost_cents": 3_500_000,   # 35 000 ₽
        "upgrade_to": "shop",
    },
    "shop": {
        "label": "Магазин",
        "rent_cents": 1_200_00,
        "capacity": 1200,
        "demand_mult": 1.55,
        "upgrade_cost_cents": 12_000_000,  # 120 000 ₽
        "upgrade_to": "chain",
    },
    "chain": {
        "label": "Торговая сеть",
        "rent_cents": 3_500_00,
        "capacity": 3000,
        "demand_mult": 2.1,
        "upgrade_cost_cents": None,
        "upgrade_to": None,
    },
}

START_CASH_CENTS = 2_500_000  # 25 000 ₽
NEW_STORE_COST_CENTS = 9_000_000  # 90 000 ₽
NEW_STORE_CASH_CENTS = 5_000_000  # 50 000 ₽ стартовый капитал новой точки


def db_path() -> Path:
    return Path(os.environ.get("LAREK_DB", str(DEFAULT_DB)))


def connect() -> sqlite3.Connection:
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(
        str(path),
        timeout=15,
        isolation_level=None,
        check_same_thread=False,
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


def tx(conn: sqlite3.Connection):
    """Транзакция: явный BEGIN IMMEDIATE, чтобы день закрывался целиком."""
    return _Tx(conn)


class _Tx:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def __enter__(self) -> sqlite3.Connection:
        self.conn.execute("BEGIN IMMEDIATE")
        return self.conn

    def __exit__(self, exc_type, exc, tb) -> bool:
        if exc_type is None:
            self.conn.execute("COMMIT")
        else:
            self.conn.execute("ROLLBACK")
        return False


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    row = conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
    if row is None:
        conn.execute(
            "INSERT OR REPLACE INTO meta(key, value) VALUES ('schema_version', ?)",
            (SCHEMA_VERSION,),
        )
    seed_if_empty(conn)


def seed_if_empty(conn: sqlite3.Connection) -> None:
    row = conn.execute("SELECT COUNT(*) AS n FROM stores").fetchone()
    if row and row["n"] > 0:
        return
    seed(conn)


def seed(conn: sqlite3.Connection) -> None:
    """Чистый старт: один ларёк, каталог товаров, немного товара на полке."""
    with tx(conn):
        for table in (
            "operation_items",
            "operations",
            "automation_rules",
            "demand_state",
            "adaptation_log",
            "day_stats",
            "events",
            "stock",
            "stores",
            "products",
            "meta",
        ):
            conn.execute(f"DELETE FROM {table}")
        conn.execute("DELETE FROM sqlite_sequence")

        conn.execute("INSERT INTO meta(key, value) VALUES ('day', '0')")
        conn.execute("INSERT INTO meta(key, value) VALUES ('seed', 'larek-2026')")
        conn.execute(
            "INSERT INTO meta(key, value) VALUES ('schema_version', ?)", (SCHEMA_VERSION,)
        )

        for sku, name, cat, emoji, cost, price, demand, min_tier in PRODUCTS:
            conn.execute(
                """INSERT INTO products
                   (sku, name, category, emoji, cost_cents, price_cents, base_demand, min_tier)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (sku, name, cat, emoji, cost, price, demand, min_tier),
            )

        kiosk = TIERS["kiosk"]
        cur = conn.execute(
            """INSERT INTO stores
               (name, city, tier, cash_cents, initial_cents, rent_cents, capacity, opened_day)
               VALUES (?, ?, 'kiosk', ?, ?, ?, ?, 0)""",
            (
                "Ларёк у остановки",
                "Брянск",
                START_CASH_CENTS,
                START_CASH_CENTS,
                kiosk["rent_cents"],
                kiosk["capacity"],
            ),
        )
        store_id = cur.lastrowid

        # Стартовая полка: по 10-20 единиц ходовых товаров.
        starter = {
            "MILK": 12,
            "BREAD": 18,
            "WATER": 24,
            "CHOC": 10,
            "EGGS": 8,
            "TEA": 6,
        }
        opening_items = []
        for sku, qty in starter.items():
            prod = conn.execute(
                "SELECT id, price_cents, cost_cents FROM products WHERE sku = ?", (sku,)
            ).fetchone()
            conn.execute(
                "INSERT INTO stock(store_id, product_id, qty, price_cents) VALUES (?, ?, ?, ?)",
                (store_id, prod["id"], qty, prod["price_cents"]),
            )
            conn.execute(
                """INSERT INTO demand_state(store_id, product_id, weight, updated_day, signal)
                   VALUES (?, ?, 1.0, 0, 'стартовое значение')""",
                (store_id, prod["id"]),
            )
            opening_items.append((prod["id"], qty, prod["cost_cents"], qty * prod["cost_cents"]))

        # Нулевая операция: фиксирует стартовый остаток, чтобы сверка склада
        # считалась от журнала, а не от «магических» чисел в таблице stock.
        cur = conn.execute(
            """INSERT INTO operations(day, ts, type, store_id, amount_cents, note, meta_json)
               VALUES (0, ?, 'opening', ?, 0, 'Стартовый ассортимент ларька', '{}')""",
            (datetime.now(timezone.utc).isoformat(timespec="seconds"), store_id),
        )
        opening_id = cur.lastrowid
        for product_id, qty, unit, amount in opening_items:
            conn.execute(
                """INSERT INTO operation_items(operation_id, product_id, qty, unit_cents, amount_cents)
                   VALUES (?, ?, ?, ?, ?)""",
                (opening_id, product_id, qty, unit, amount),
            )

        conn.execute(
            "INSERT INTO events(day, kind, message) VALUES (0, 'start', "
            "'Ларёк открыт. На полке шесть ходовых товаров, в кассе 25 000 ₽.')"
        )


def get_meta(conn: sqlite3.Connection, key: str, default: str = "") -> str:
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)", (key, value))
