from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


DocumentType = Literal["voucherExport", "tallyResponse"]
ImportStatus = Literal["completed", "partial", "failed"]
BusinessStatus = Literal["succeeded", "failed"]


class Summary(BaseModel):
    vouchers: int = 0
    ledgerEntries: int = 0
    inventoryEntries: int = 0
    warnings: int = 0
    errors: int = 0


class ImportUploadResponse(BaseModel):
    importId: str
    documentType: DocumentType
    status: ImportStatus
    duplicate: bool
    summary: Summary


class TallyResponseDetails(BaseModel):
    businessStatus: BusinessStatus
    counters: dict[str, str]
    lineError: str | None = None


class ImportDetailsResponse(BaseModel):
    importId: str
    documentType: DocumentType
    status: ImportStatus
    contentHash: str
    detectedEncoding: str
    summary: Summary
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    tallyResponse: TallyResponseDetails | None = None


class VoucherListResponse(BaseModel):
    items: list[dict[str, Any]]
    count: int


class HealthResponse(BaseModel):
    status: str
    service: str
