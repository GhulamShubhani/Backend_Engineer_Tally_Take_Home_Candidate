from __future__ import annotations

import json
import sqlite3
from typing import Any


def fetch_import_by_hash(conn: sqlite3.Connection, content_hash: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM imports WHERE content_hash = ?",
        (content_hash,),
    ).fetchone()


def fetch_import_by_id(conn: sqlite3.Connection, import_id: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM imports WHERE import_id = ?",
        (import_id,),
    ).fetchone()


def fetch_all_imports(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(
        """
        SELECT * FROM imports
        ORDER BY created_at DESC, import_id ASC
        """
    ).fetchall()


def fetch_messages(conn: sqlite3.Connection, import_id: str, kind: str) -> list[str]:
    rows = conn.execute(
        """
        SELECT message FROM import_messages
        WHERE import_id = ? AND kind = ?
        ORDER BY position ASC, id ASC
        """,
        (import_id, kind),
    ).fetchall()
    return [r["message"] for r in rows]


def insert_import_atomic(
    conn: sqlite3.Connection,
    *,
    import_id: str,
    content_hash: str,
    document_type: str,
    status: str,
    detected_encoding: str,
    raw_path: str,
    summary: dict[str, int],
    tally_response: dict[str, Any] | None,
    warnings: list[str],
    errors: list[str],
    vouchers: list[dict[str, Any]],
) -> tuple[bool, str]:
    try:
        with conn:
            conn.execute(
                """
                INSERT INTO imports (
                    import_id, content_hash, document_type, status,
                    detected_encoding, raw_path, summary_json, tally_response_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    import_id,
                    content_hash,
                    document_type,
                    status,
                    detected_encoding,
                    raw_path,
                    json.dumps(summary),
                    json.dumps(tally_response) if tally_response is not None else None,
                ),
            )
            for i, msg in enumerate(warnings):
                conn.execute(
                    """
                    INSERT INTO import_messages (import_id, kind, message, position)
                    VALUES (?, 'warning', ?, ?)
                    """,
                    (import_id, msg, i),
                )
            for i, msg in enumerate(errors):
                conn.execute(
                    """
                    INSERT INTO import_messages (import_id, kind, message, position)
                    VALUES (?, 'error', ?, ?)
                    """,
                    (import_id, msg, i),
                )
            for voucher in vouchers:
                _insert_voucher(conn, import_id, voucher)
        return True, import_id
    except sqlite3.IntegrityError:
        existing = fetch_import_by_hash(conn, content_hash)
        if existing is None:
            raise
        return False, existing["import_id"]


def _insert_rate_details(
    conn: sqlite3.Connection,
    owner_kind: str,
    owner_id: int,
    rate_details: list[dict[str, Any]],
) -> None:
    for idx, detail in enumerate(rate_details):
        conn.execute(
            """
            INSERT INTO rate_details (
                owner_kind, owner_id, detail_index, duty_head, rate
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (
                owner_kind,
                owner_id,
                idx,
                detail.get("dutyHead"),
                detail.get("rate"),
            ),
        )


def _insert_voucher(
    conn: sqlite3.Connection,
    import_id: str,
    voucher: dict[str, Any],
) -> None:
    attrs = voucher.get("attributes") or {}
    cur = conn.execute(
        """
        INSERT INTO vouchers (
            import_id, voucher_index, vchtype, action, date,
            voucher_type, voucher_number, party_ledger_name, narration
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            import_id,
            voucher["source"]["voucherIndex"],
            attrs.get("VCHTYPE"),
            attrs.get("ACTION"),
            voucher.get("date"),
            voucher.get("voucherType"),
            voucher.get("voucherNumber"),
            voucher.get("partyLedgerName"),
            voucher.get("narration"),
        ),
    )
    voucher_id = int(cur.lastrowid)

    for entry_index, entry in enumerate(voucher.get("ledgerEntries") or []):
        cur = conn.execute(
            """
            INSERT INTO ledger_entries (
                voucher_id, entry_index, source_tag, ledger_name,
                is_deemed_positive, amount
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                voucher_id,
                entry_index,
                entry.get("sourceTag"),
                entry.get("ledgerName"),
                entry.get("isDeemedPositive"),
                entry.get("amount"),
            ),
        )
        ledger_id = int(cur.lastrowid)
        for alloc_index, bill in enumerate(entry.get("billAllocations") or []):
            conn.execute(
                """
                INSERT INTO bill_allocations (
                    ledger_entry_id, alloc_index, name, bill_type, amount
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    ledger_id,
                    alloc_index,
                    bill.get("name"),
                    bill.get("billType"),
                    bill.get("amount"),
                ),
            )
        for alloc_index, bank in enumerate(entry.get("bankAllocations") or []):
            conn.execute(
                """
                INSERT INTO bank_allocations (
                    ledger_entry_id, alloc_index, date, name, transaction_type, amount
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    ledger_id,
                    alloc_index,
                    bank.get("date"),
                    bank.get("name"),
                    bank.get("transactionType"),
                    bank.get("amount"),
                ),
            )
        _insert_rate_details(conn, "ledger_entry", ledger_id, entry.get("rateDetails") or [])

    for entry_index, entry in enumerate(voucher.get("inventoryEntries") or []):
        cur = conn.execute(
            """
            INSERT INTO inventory_entries (
                voucher_id, entry_index, source_tag, stock_item_name,
                is_deemed_positive, actual_qty, billed_qty, rate, amount
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                voucher_id,
                entry_index,
                entry.get("sourceTag"),
                entry.get("stockItemName"),
                entry.get("isDeemedPositive"),
                entry.get("actualQty"),
                entry.get("billedQty"),
                entry.get("rate"),
                entry.get("amount"),
            ),
        )
        inv_id = int(cur.lastrowid)
        for alloc_index, batch in enumerate(entry.get("batchAllocations") or []):
            conn.execute(
                """
                INSERT INTO batch_allocations (
                    inventory_entry_id, alloc_index, godown_name, batch_name,
                    actual_qty, billed_qty, amount
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    inv_id,
                    alloc_index,
                    batch.get("godownName"),
                    batch.get("batchName"),
                    batch.get("actualQty"),
                    batch.get("billedQty"),
                    batch.get("amount"),
                ),
            )
        for alloc_index, acct in enumerate(entry.get("accountingAllocations") or []):
            cur = conn.execute(
                """
                INSERT INTO accounting_allocations (
                    inventory_entry_id, alloc_index, ledger_name,
                    is_deemed_positive, amount
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    inv_id,
                    alloc_index,
                    acct.get("ledgerName"),
                    acct.get("isDeemedPositive"),
                    acct.get("amount"),
                ),
            )
            acct_id = int(cur.lastrowid)
            _insert_rate_details(
                conn,
                "accounting_allocation",
                acct_id,
                acct.get("rateDetails") or [],
            )
        _insert_rate_details(
            conn, "inventory_entry", inv_id, entry.get("rateDetails") or []
        )


def _load_rate_details(
    conn: sqlite3.Connection,
    owner_kind: str,
    owner_id: int,
) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT duty_head, rate FROM rate_details
        WHERE owner_kind = ? AND owner_id = ?
        ORDER BY detail_index ASC
        """,
        (owner_kind, owner_id),
    ).fetchall()
    return [{"dutyHead": r["duty_head"], "rate": r["rate"]} for r in rows]


def load_vouchers_for_import(
    conn: sqlite3.Connection,
    import_row: sqlite3.Row,
) -> list[dict[str, Any]]:
    import_id = import_row["import_id"]
    content_hash = import_row["content_hash"]
    voucher_rows = conn.execute(
        """
        SELECT * FROM vouchers
        WHERE import_id = ?
        ORDER BY voucher_index ASC
        """,
        (import_id,),
    ).fetchall()

    items: list[dict[str, Any]] = []
    for v in voucher_rows:
        ledger_rows = conn.execute(
            """
            SELECT * FROM ledger_entries
            WHERE voucher_id = ?
            ORDER BY entry_index ASC
            """,
            (v["id"],),
        ).fetchall()
        ledger_entries: list[dict[str, Any]] = []
        for ledger in ledger_rows:
            bills = conn.execute(
                """
                SELECT * FROM bill_allocations
                WHERE ledger_entry_id = ?
                ORDER BY alloc_index ASC
                """,
                (ledger["id"],),
            ).fetchall()
            banks = conn.execute(
                """
                SELECT * FROM bank_allocations
                WHERE ledger_entry_id = ?
                ORDER BY alloc_index ASC
                """,
                (ledger["id"],),
            ).fetchall()
            ledger_entries.append(
                {
                    "sourceTag": ledger["source_tag"],
                    "ledgerName": ledger["ledger_name"],
                    "isDeemedPositive": ledger["is_deemed_positive"],
                    "amount": ledger["amount"],
                    "billAllocations": [
                        {
                            "name": b["name"],
                            "billType": b["bill_type"],
                            "amount": b["amount"],
                        }
                        for b in bills
                    ],
                    "bankAllocations": [
                        {
                            "date": b["date"],
                            "name": b["name"],
                            "transactionType": b["transaction_type"],
                            "amount": b["amount"],
                        }
                        for b in banks
                    ],
                    "rateDetails": _load_rate_details(conn, "ledger_entry", ledger["id"]),
                }
            )

        inv_rows = conn.execute(
            """
            SELECT * FROM inventory_entries
            WHERE voucher_id = ?
            ORDER BY entry_index ASC
            """,
            (v["id"],),
        ).fetchall()
        inventory_entries: list[dict[str, Any]] = []
        for inv in inv_rows:
            batches = conn.execute(
                """
                SELECT * FROM batch_allocations
                WHERE inventory_entry_id = ?
                ORDER BY alloc_index ASC
                """,
                (inv["id"],),
            ).fetchall()
            accts = conn.execute(
                """
                SELECT * FROM accounting_allocations
                WHERE inventory_entry_id = ?
                ORDER BY alloc_index ASC
                """,
                (inv["id"],),
            ).fetchall()
            accounting_allocations = []
            for acct in accts:
                accounting_allocations.append(
                    {
                        "ledgerName": acct["ledger_name"],
                        "isDeemedPositive": acct["is_deemed_positive"],
                        "amount": acct["amount"],
                        "rateDetails": _load_rate_details(
                            conn, "accounting_allocation", acct["id"]
                        ),
                    }
                )
            inventory_entries.append(
                {
                    "sourceTag": inv["source_tag"],
                    "stockItemName": inv["stock_item_name"],
                    "isDeemedPositive": inv["is_deemed_positive"],
                    "actualQty": inv["actual_qty"],
                    "billedQty": inv["billed_qty"],
                    "rate": inv["rate"],
                    "amount": inv["amount"],
                    "batchAllocations": [
                        {
                            "godownName": b["godown_name"],
                            "batchName": b["batch_name"],
                            "actualQty": b["actual_qty"],
                            "billedQty": b["billed_qty"],
                            "amount": b["amount"],
                        }
                        for b in batches
                    ],
                    "accountingAllocations": accounting_allocations,
                    "rateDetails": _load_rate_details(conn, "inventory_entry", inv["id"]),
                }
            )

        items.append(
            {
                "source": {
                    "importId": import_id,
                    "contentHash": content_hash,
                    "voucherIndex": v["voucher_index"],
                },
                "attributes": {
                    "VCHTYPE": v["vchtype"],
                    "ACTION": v["action"],
                },
                "date": v["date"],
                "voucherType": v["voucher_type"],
                "voucherNumber": v["voucher_number"],
                "partyLedgerName": v["party_ledger_name"],
                "narration": v["narration"],
                "ledgerEntries": ledger_entries,
                "inventoryEntries": inventory_entries,
                "warnings": [],
            }
        )
    return items
