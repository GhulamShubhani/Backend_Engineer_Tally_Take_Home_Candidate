# Tally XML Ingestion Service

Small FastAPI service that accepts Tally XML uploads, stores them in SQLite, and returns normalized vouchers.

Active time: about 5.5 hours.

## Setup

Python 3.11+ recommended.

```bash
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

## Run

```bash
python -m uvicorn app.main:app --reload --port 8000
```

Tests:

```bash
python -m pytest -q
```

DB file: `data/tally.db`  
Raw uploads: `data/uploads/{sha256}.bin`  
Schema is created on startup in `app/db.py`.

Env vars (optional):

- `TALLY_DB_PATH` (default `data/tally.db`)
- `TALLY_DATA_DIR` (default `data`)
- `TALLY_MAX_UPLOAD_BYTES` (default `10485760`)

## API examples

```bash
curl -s http://127.0.0.1:8000/health

curl -s -X POST http://127.0.0.1:8000/api/tally/imports \
  -F "file=@Doc/fixtures/01_receipt_with_allocations.xml"

curl -s http://127.0.0.1:8000/api/tally/imports
curl -s http://127.0.0.1:8000/api/tally/imports/{importId}
curl -s http://127.0.0.1:8000/api/tally/imports/{importId}/vouchers
```

`06_duplicate_receipt.xml` has the same bytes as `01`, so a second upload returns HTTP 200 with `duplicate: true`.

## Done

Core endpoints, voucher normalization, encodings (UTF-8 / BOM / UTF-16), illegal control-ref recovery, empty collection, unknown-child warnings, SHA-256 idempotency, Tally RESPONSE business failure handling, upload size limit, DTD/entity rejection, and behavioral tests.

Optional work included: concurrent duplicate upload test.

Not done: streaming large XML, per-voucher partial failure, IMPORTRESULT envelope.

Risk if left as-is: large files are fully loaded into memory; SQLite is fine for local demo, not multi-writer production.

## Design

Relational tables for import → voucher → ledger/inventory → allocations / rate details. Amounts stay as text. Content hash uniqueness is enforced by SQLite `UNIQUE(content_hash)`.

Parser only reads direct children so nested `AMOUNT` values do not overwrite each other.

Security: size limit, reject DOCTYPE/ENTITY, parse with `defusedxml`, no raw XML in logs, structured API errors without stack traces or local paths.

## Large file note (500 MB)

For production I would stream the upload to object storage while hashing, insert an import row by content hash first, then SAX/pull-parse one voucher at a time with DB checkpoints. Workers + queue for backpressure, timeouts at proxy and worker, and retention cleanup for raw objects. Core here still loads the decoded document in memory.

## Assumptions

Only `ENVELOPE` voucher collections and `RESPONSE` roots are supported. Tally counters stay as source strings. Import-level unknown-child warnings show on import details.

## AI disclosure

Used Cursor while building and testing. I checked the fixtures, ownership rules, idempotency, and API behavior myself and can explain or change the design in interview.
