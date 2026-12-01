from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import uuid
from typing import Any
from xml.etree.ElementTree import ParseError

from defusedxml import ElementTree as DET

from app.config import MAX_UPLOAD_BYTES, UPLOAD_DIR
from app.encoding import detect_and_decode
from app.errors import AppError
from app.normalize import normalize_document
from app.repository import (
    fetch_all_imports,
    fetch_import_by_id,
    fetch_messages,
    insert_import_atomic,
    load_vouchers_for_import,
)
from app.sanitize import normalize_xml_declaration_encoding, sanitize_illegal_char_refs

_DTD_OR_ENTITY_RE = re.compile(
    r"<!DOCTYPE|<!ENTITY",
    re.IGNORECASE,
)


def content_hash(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _reject_unsafe_xml_prose(text: str) -> None:
    if _DTD_OR_ENTITY_RE.search(text):
        raise AppError(
            "XML containing DTD or entity declarations is rejected.",
            status_code=400,
            code="unsafe_xml",
        )


def process_upload(conn: sqlite3.Connection, raw: bytes, filename: str | None) -> dict[str, Any]:
    if len(raw) == 0:
        raise AppError("Uploaded file is empty.", status_code=400, code="empty_upload")
    if len(raw) > MAX_UPLOAD_BYTES:
        raise AppError(
            f"Upload exceeds configured limit of {MAX_UPLOAD_BYTES} bytes.",
            status_code=413,
            code="upload_too_large",
            details={"maxUploadBytes": MAX_UPLOAD_BYTES, "receivedBytes": len(raw)},
        )

    digest = content_hash(raw)

    existing = conn.execute(
        "SELECT * FROM imports WHERE content_hash = ?",
        (digest,),
    ).fetchone()
    if existing is not None:
        summary = json.loads(existing["summary_json"])
        return {
            "importId": existing["import_id"],
            "documentType": existing["document_type"],
            "status": existing["status"],
            "duplicate": True,
            "summary": summary,
        }

    try:
        decoded = detect_and_decode(raw)
    except UnicodeDecodeError as exc:
        raise AppError(
            "Unable to decode uploaded bytes as UTF-8 or UTF-16.",
            status_code=400,
            code="encoding_error",
            details={"reason": str(exc)},
        ) from exc

    sanitized = sanitize_illegal_char_refs(decoded.text)
    parse_text = normalize_xml_declaration_encoding(sanitized.text, "UTF-8")
    _reject_unsafe_xml_prose(parse_text)

    try:
        root = DET.fromstring(parse_text.encode("utf-8"))
    except ParseError as exc:
        raise AppError(
            "Uploaded document is not well-formed XML after recoverable sanitization.",
            status_code=400,
            code="malformed_xml",
            details={"reason": str(exc)},
        ) from exc
    except Exception as exc:
        raise AppError(
            "XML rejected for security or parse reasons.",
            status_code=400,
            code="xml_rejected",
            details={"reason": type(exc).__name__},
        ) from exc

    import_id = str(uuid.uuid4())
    try:
        parsed = normalize_document(
            root,
            import_id=import_id,
            content_hash=digest,
            preexisting_warnings=sanitized.warnings,
        )
    except ValueError as exc:
        raise AppError(
            str(exc),
            status_code=400,
            code="unsupported_document",
        ) from exc

    status = "completed"
    if parsed.errors and not parsed.vouchers and parsed.document_type == "voucherExport":
        if any("missing BODY/DATA/COLLECTION" in e for e in parsed.errors):
            status = "failed"

    raw_path = UPLOAD_DIR / f"{digest}.bin"
    if not raw_path.exists():
        raw_path.write_bytes(raw)

    created, resolved_id = insert_import_atomic(
        conn,
        import_id=import_id,
        content_hash=digest,
        document_type=parsed.document_type,
        status=status,
        detected_encoding=decoded.detected_encoding,
        raw_path=str(raw_path.name),
        summary=parsed.summary,
        tally_response=parsed.tally_response,
        warnings=parsed.warnings,
        errors=parsed.errors,
        vouchers=parsed.vouchers,
    )

    row = fetch_import_by_id(conn, resolved_id)
    assert row is not None
    summary = json.loads(row["summary_json"])
    return {
        "importId": resolved_id,
        "documentType": row["document_type"],
        "status": row["status"],
        "duplicate": not created,
        "summary": summary,
    }


def list_imports(conn: sqlite3.Connection) -> dict[str, Any]:
    rows = fetch_all_imports(conn)
    items = [
        {
            "importId": row["import_id"],
            "documentType": row["document_type"],
            "status": row["status"],
            "contentHash": row["content_hash"],
            "detectedEncoding": row["detected_encoding"],
            "summary": json.loads(row["summary_json"]),
            "createdAt": row["created_at"],
        }
        for row in rows
    ]
    return {"items": items, "count": len(items)}


def get_import_details(conn: sqlite3.Connection, import_id: str) -> dict[str, Any]:
    row = fetch_import_by_id(conn, import_id)
    if row is None:
        raise AppError("Import not found.", status_code=404, code="not_found")

    details: dict[str, Any] = {
        "importId": row["import_id"],
        "documentType": row["document_type"],
        "status": row["status"],
        "contentHash": row["content_hash"],
        "detectedEncoding": row["detected_encoding"],
        "summary": json.loads(row["summary_json"]),
        "warnings": fetch_messages(conn, import_id, "warning"),
        "errors": fetch_messages(conn, import_id, "error"),
    }
    if row["tally_response_json"]:
        details["tallyResponse"] = json.loads(row["tally_response_json"])
    return details


def get_import_vouchers(conn: sqlite3.Connection, import_id: str) -> dict[str, Any]:
    row = fetch_import_by_id(conn, import_id)
    if row is None:
        raise AppError("Import not found.", status_code=404, code="not_found")
    items = load_vouchers_for_import(conn, row)
    return {"items": items, "count": len(items)}
