from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator, Iterator

from fastapi import Depends, FastAPI, File, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.config import MAX_UPLOAD_BYTES
from app.db import connect, init_db
from app.errors import AppError, error_body
from app.schemas import HealthResponse
from app.service import get_import_details, get_import_vouchers, list_imports, process_upload

logger = logging.getLogger("tally_ingest")
logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    conn = connect()
    try:
        init_db(conn)
    finally:
        conn.close()
    yield


app = FastAPI(
    title="Tally XML Ingestion Service",
    version="1.0.0",
    lifespan=lifespan,
)


def get_db() -> Iterator:
    conn = connect()
    conn.execute("PRAGMA busy_timeout = 5000")
    try:
        yield conn
    finally:
        conn.close()


@app.exception_handler(AppError)
async def app_error_handler(_: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content=error_body(exc))


@app.exception_handler(RequestValidationError)
async def validation_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "validation_error",
                "message": "Request validation failed.",
                "details": {"issues": exc.errors()},
            }
        },
    )


@app.exception_handler(Exception)
async def unhandled_handler(_: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled error: %s", type(exc).__name__)
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "code": "internal_error",
                "message": "An unexpected error occurred.",
                "details": {},
            }
        },
    )


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok", service="tally-xml-ingestion")


@app.post("/api/tally/imports", status_code=201)
async def import_xml(
    file: UploadFile = File(...),
    db=Depends(get_db),
) -> JSONResponse:
    raw = await file.read()
    if len(raw) > MAX_UPLOAD_BYTES:
        raise AppError(
            f"Upload exceeds configured limit of {MAX_UPLOAD_BYTES} bytes.",
            status_code=413,
            code="upload_too_large",
        )

    result = process_upload(db, raw, file.filename)
    status_code = 200 if result["duplicate"] else 201
    return JSONResponse(status_code=status_code, content=result)


@app.get("/api/tally/imports")
def imports_list(db=Depends(get_db)) -> dict:
    return list_imports(db)


@app.get("/api/tally/imports/{import_id}")
def import_details(import_id: str, db=Depends(get_db)) -> dict:
    return get_import_details(db, import_id)


@app.get("/api/tally/imports/{import_id}/vouchers")
def import_vouchers(import_id: str, db=Depends(get_db)) -> dict:
    return get_import_vouchers(db, import_id)
