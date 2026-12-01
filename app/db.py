from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from app.config import DB_PATH

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS imports (
    import_id TEXT PRIMARY KEY,
    content_hash TEXT NOT NULL UNIQUE,
    document_type TEXT NOT NULL,
    status TEXT NOT NULL,
    detected_encoding TEXT NOT NULL,
    raw_path TEXT NOT NULL,
    summary_json TEXT NOT NULL,
    tally_response_json TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS import_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    import_id TEXT NOT NULL REFERENCES imports(import_id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('warning', 'error')),
    message TEXT NOT NULL,
    position INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS vouchers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    import_id TEXT NOT NULL REFERENCES imports(import_id) ON DELETE CASCADE,
    voucher_index INTEGER NOT NULL,
    vchtype TEXT,
    action TEXT,
    date TEXT,
    voucher_type TEXT,
    voucher_number TEXT,
    party_ledger_name TEXT,
    narration TEXT,
    UNIQUE (import_id, voucher_index)
);

CREATE TABLE IF NOT EXISTS ledger_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    voucher_id INTEGER NOT NULL REFERENCES vouchers(id) ON DELETE CASCADE,
    entry_index INTEGER NOT NULL,
    source_tag TEXT NOT NULL,
    ledger_name TEXT,
    is_deemed_positive TEXT,
    amount TEXT,
    UNIQUE (voucher_id, entry_index)
);

CREATE TABLE IF NOT EXISTS bill_allocations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ledger_entry_id INTEGER NOT NULL REFERENCES ledger_entries(id) ON DELETE CASCADE,
    alloc_index INTEGER NOT NULL,
    name TEXT,
    bill_type TEXT,
    amount TEXT,
    UNIQUE (ledger_entry_id, alloc_index)
);

CREATE TABLE IF NOT EXISTS bank_allocations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ledger_entry_id INTEGER NOT NULL REFERENCES ledger_entries(id) ON DELETE CASCADE,
    alloc_index INTEGER NOT NULL,
    date TEXT,
    name TEXT,
    transaction_type TEXT,
    amount TEXT,
    UNIQUE (ledger_entry_id, alloc_index)
);

CREATE TABLE IF NOT EXISTS inventory_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    voucher_id INTEGER NOT NULL REFERENCES vouchers(id) ON DELETE CASCADE,
    entry_index INTEGER NOT NULL,
    source_tag TEXT NOT NULL,
    stock_item_name TEXT,
    is_deemed_positive TEXT,
    actual_qty TEXT,
    billed_qty TEXT,
    rate TEXT,
    amount TEXT,
    UNIQUE (voucher_id, entry_index)
);

CREATE TABLE IF NOT EXISTS batch_allocations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    inventory_entry_id INTEGER NOT NULL REFERENCES inventory_entries(id) ON DELETE CASCADE,
    alloc_index INTEGER NOT NULL,
    godown_name TEXT,
    batch_name TEXT,
    actual_qty TEXT,
    billed_qty TEXT,
    amount TEXT,
    UNIQUE (inventory_entry_id, alloc_index)
);

CREATE TABLE IF NOT EXISTS accounting_allocations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    inventory_entry_id INTEGER NOT NULL REFERENCES inventory_entries(id) ON DELETE CASCADE,
    alloc_index INTEGER NOT NULL,
    ledger_name TEXT,
    is_deemed_positive TEXT,
    amount TEXT,
    UNIQUE (inventory_entry_id, alloc_index)
);

CREATE TABLE IF NOT EXISTS rate_details (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_kind TEXT NOT NULL CHECK (
        owner_kind IN ('ledger_entry', 'inventory_entry', 'accounting_allocation')
    ),
    owner_id INTEGER NOT NULL,
    detail_index INTEGER NOT NULL,
    duty_head TEXT,
    rate TEXT,
    UNIQUE (owner_kind, owner_id, detail_index)
);

CREATE INDEX IF NOT EXISTS idx_vouchers_import ON vouchers(import_id);
CREATE INDEX IF NOT EXISTS idx_ledger_voucher ON ledger_entries(voucher_id);
CREATE INDEX IF NOT EXISTS idx_inventory_voucher ON inventory_entries(voucher_id);
CREATE INDEX IF NOT EXISTS idx_rate_owner ON rate_details(owner_kind, owner_id);
"""


def connect(db_path: Path | None = None) -> sqlite3.Connection:
    path = db_path or DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


@contextmanager
def get_connection(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    conn = connect(db_path)
    try:
        yield conn
    finally:
        conn.close()
