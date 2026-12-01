from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from xml.etree.ElementTree import Element

VOUCHER_SCALAR_TAGS = {
    "DATE",
    "VOUCHERTYPENAME",
    "VOUCHERNUMBER",
    "PARTYLEDGERNAME",
    "NARRATION",
}
VOUCHER_LIST_TAGS = {
    "ALLLEDGERENTRIES.LIST",
    "LEDGERENTRIES.LIST",
    "ALLINVENTORYENTRIES.LIST",
}
LEDGER_SCALAR_TAGS = {"LEDGERNAME", "ISDEEMEDPOSITIVE", "AMOUNT"}
LEDGER_LIST_TAGS = {
    "BILLALLOCATIONS.LIST",
    "BANKALLOCATIONS.LIST",
    "RATEDETAILS.LIST",
}
INVENTORY_SCALAR_TAGS = {
    "STOCKITEMNAME",
    "ISDEEMEDPOSITIVE",
    "ACTUALQTY",
    "BILLEDQTY",
    "RATE",
    "AMOUNT",
}
INVENTORY_LIST_TAGS = {
    "BATCHALLOCATIONS.LIST",
    "ACCOUNTINGALLOCATIONS.LIST",
    "RATEDETAILS.LIST",
}
BILL_SCALAR_TAGS = {"NAME", "BILLTYPE", "AMOUNT"}
BANK_SCALAR_TAGS = {"DATE", "NAME", "TRANSACTIONTYPE", "AMOUNT"}
BATCH_SCALAR_TAGS = {
    "GODOWNNAME",
    "BATCHNAME",
    "ACTUALQTY",
    "BILLEDQTY",
    "AMOUNT",
}
ACCOUNTING_SCALAR_TAGS = {"LEDGERNAME", "ISDEEMEDPOSITIVE", "AMOUNT"}
ACCOUNTING_LIST_TAGS = {"RATEDETAILS.LIST"}
RATE_SCALAR_TAGS = {"GSTRATEDUTYHEAD", "GSTRATE"}

RESPONSE_COUNTER_TAGS = ("CREATED", "ALTERED", "DELETED", "IGNORED", "ERRORS")


@dataclass
class ParsedDocument:
    document_type: str
    vouchers: list[dict[str, Any]] = field(default_factory=list)
    tally_response: dict[str, Any] | None = None
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def summary(self) -> dict[str, int]:
        ledger_entries = sum(len(v.get("ledgerEntries", [])) for v in self.vouchers)
        inventory_entries = sum(
            len(v.get("inventoryEntries", [])) for v in self.vouchers
        )
        return {
            "vouchers": len(self.vouchers),
            "ledgerEntries": ledger_entries,
            "inventoryEntries": inventory_entries,
            "warnings": len(self.warnings),
            "errors": len(self.errors),
        }


def _local(tag: str) -> str:
    if "}" in tag:
        return tag.rsplit("}", 1)[-1]
    return tag


def _text(el: Element | None) -> str | None:
    if el is None:
        return None
    if el.text is None:
        return ""
    return el.text


def _direct_children(parent: Element) -> list[Element]:
    return list(parent)


def _warn_unknown(
    warnings: list[str],
    *,
    parent_label: str,
    tag: str,
    known: set[str],
) -> None:
    if tag not in known:
        warnings.append(
            f"Unknown child '{tag}' under {parent_label} was retained in raw "
            "upload but not normalized."
        )


def _parse_rate_details(
    parent: Element,
    warnings: list[str],
    parent_label: str,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for child in _direct_children(parent):
        tag = _local(child.tag)
        if tag != "RATEDETAILS.LIST":
            continue
        known = RATE_SCALAR_TAGS
        for grandchild in _direct_children(child):
            gtag = _local(grandchild.tag)
            _warn_unknown(
                warnings,
                parent_label=f"{parent_label}/RATEDETAILS.LIST",
                tag=gtag,
                known=known,
            )
        items.append(
            {
                "dutyHead": _text(next((c for c in child if _local(c.tag) == "GSTRATEDUTYHEAD"), None)),
                "rate": _text(next((c for c in child if _local(c.tag) == "GSTRATE"), None)),
            }
        )
    return items


def _parse_bill_allocations(ledger_el: Element, warnings: list[str]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for child in _direct_children(ledger_el):
        if _local(child.tag) != "BILLALLOCATIONS.LIST":
            continue
        for grandchild in _direct_children(child):
            _warn_unknown(
                warnings,
                parent_label="BILLALLOCATIONS.LIST",
                tag=_local(grandchild.tag),
                known=BILL_SCALAR_TAGS,
            )
        items.append(
            {
                "name": _text(next((c for c in child if _local(c.tag) == "NAME"), None)),
                "billType": _text(next((c for c in child if _local(c.tag) == "BILLTYPE"), None)),
                "amount": _text(next((c for c in child if _local(c.tag) == "AMOUNT"), None)),
            }
        )
    return items


def _parse_bank_allocations(ledger_el: Element, warnings: list[str]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for child in _direct_children(ledger_el):
        if _local(child.tag) != "BANKALLOCATIONS.LIST":
            continue
        for grandchild in _direct_children(child):
            _warn_unknown(
                warnings,
                parent_label="BANKALLOCATIONS.LIST",
                tag=_local(grandchild.tag),
                known=BANK_SCALAR_TAGS,
            )
        items.append(
            {
                "date": _text(next((c for c in child if _local(c.tag) == "DATE"), None)),
                "name": _text(next((c for c in child if _local(c.tag) == "NAME"), None)),
                "transactionType": _text(
                    next((c for c in child if _local(c.tag) == "TRANSACTIONTYPE"), None)
                ),
                "amount": _text(next((c for c in child if _local(c.tag) == "AMOUNT"), None)),
            }
        )
    return items


def _parse_ledger_entry(
    entry_el: Element,
    source_tag: str,
    warnings: list[str],
) -> dict[str, Any]:
    known = LEDGER_SCALAR_TAGS | LEDGER_LIST_TAGS
    for child in _direct_children(entry_el):
        _warn_unknown(
            warnings,
            parent_label=source_tag,
            tag=_local(child.tag),
            known=known,
        )
    return {
        "sourceTag": source_tag,
        "ledgerName": _text(next((c for c in entry_el if _local(c.tag) == "LEDGERNAME"), None)),
        "isDeemedPositive": _text(
            next((c for c in entry_el if _local(c.tag) == "ISDEEMEDPOSITIVE"), None)
        ),
        "amount": _text(next((c for c in entry_el if _local(c.tag) == "AMOUNT"), None)),
        "billAllocations": _parse_bill_allocations(entry_el, warnings),
        "bankAllocations": _parse_bank_allocations(entry_el, warnings),
        "rateDetails": _parse_rate_details(entry_el, warnings, source_tag),
    }


def _parse_batch_allocations(inv_el: Element, warnings: list[str]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for child in _direct_children(inv_el):
        if _local(child.tag) != "BATCHALLOCATIONS.LIST":
            continue
        for grandchild in _direct_children(child):
            _warn_unknown(
                warnings,
                parent_label="BATCHALLOCATIONS.LIST",
                tag=_local(grandchild.tag),
                known=BATCH_SCALAR_TAGS,
            )
        items.append(
            {
                "godownName": _text(next((c for c in child if _local(c.tag) == "GODOWNNAME"), None)),
                "batchName": _text(next((c for c in child if _local(c.tag) == "BATCHNAME"), None)),
                "actualQty": _text(next((c for c in child if _local(c.tag) == "ACTUALQTY"), None)),
                "billedQty": _text(next((c for c in child if _local(c.tag) == "BILLEDQTY"), None)),
                "amount": _text(next((c for c in child if _local(c.tag) == "AMOUNT"), None)),
            }
        )
    return items


def _parse_accounting_allocations(
    inv_el: Element,
    warnings: list[str],
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for child in _direct_children(inv_el):
        if _local(child.tag) != "ACCOUNTINGALLOCATIONS.LIST":
            continue
        known = ACCOUNTING_SCALAR_TAGS | ACCOUNTING_LIST_TAGS
        for grandchild in _direct_children(child):
            _warn_unknown(
                warnings,
                parent_label="ACCOUNTINGALLOCATIONS.LIST",
                tag=_local(grandchild.tag),
                known=known,
            )
        items.append(
            {
                "ledgerName": _text(
                    next((c for c in child if _local(c.tag) == "LEDGERNAME"), None)
                ),
                "isDeemedPositive": _text(
                    next((c for c in child if _local(c.tag) == "ISDEEMEDPOSITIVE"), None)
                ),
                "amount": _text(next((c for c in child if _local(c.tag) == "AMOUNT"), None)),
                "rateDetails": _parse_rate_details(
                    child, warnings, "ACCOUNTINGALLOCATIONS.LIST"
                ),
            }
        )
    return items


def _parse_inventory_entry(entry_el: Element, warnings: list[str]) -> dict[str, Any]:
    source_tag = "ALLINVENTORYENTRIES.LIST"
    known = INVENTORY_SCALAR_TAGS | INVENTORY_LIST_TAGS
    for child in _direct_children(entry_el):
        _warn_unknown(
            warnings,
            parent_label=source_tag,
            tag=_local(child.tag),
            known=known,
        )
    return {
        "sourceTag": source_tag,
        "stockItemName": _text(
            next((c for c in entry_el if _local(c.tag) == "STOCKITEMNAME"), None)
        ),
        "isDeemedPositive": _text(
            next((c for c in entry_el if _local(c.tag) == "ISDEEMEDPOSITIVE"), None)
        ),
        "actualQty": _text(next((c for c in entry_el if _local(c.tag) == "ACTUALQTY"), None)),
        "billedQty": _text(next((c for c in entry_el if _local(c.tag) == "BILLEDQTY"), None)),
        "rate": _text(next((c for c in entry_el if _local(c.tag) == "RATE"), None)),
        "amount": _text(next((c for c in entry_el if _local(c.tag) == "AMOUNT"), None)),
        "batchAllocations": _parse_batch_allocations(entry_el, warnings),
        "accountingAllocations": _parse_accounting_allocations(entry_el, warnings),
        "rateDetails": _parse_rate_details(entry_el, warnings, source_tag),
    }


def _parse_voucher(
    voucher_el: Element,
    *,
    import_id: str,
    content_hash: str,
    voucher_index: int,
    warnings: list[str],
) -> dict[str, Any]:
    known = VOUCHER_SCALAR_TAGS | VOUCHER_LIST_TAGS
    for child in _direct_children(voucher_el):
        _warn_unknown(
            warnings,
            parent_label="VOUCHER",
            tag=_local(child.tag),
            known=known,
        )

    attributes = {
        "VCHTYPE": voucher_el.attrib.get("VCHTYPE"),
        "ACTION": voucher_el.attrib.get("ACTION"),
    }

    ledger_entries: list[dict[str, Any]] = []
    inventory_entries: list[dict[str, Any]] = []

    for child in _direct_children(voucher_el):
        tag = _local(child.tag)
        if tag in ("ALLLEDGERENTRIES.LIST", "LEDGERENTRIES.LIST"):
            ledger_entries.append(_parse_ledger_entry(child, tag, warnings))
        elif tag == "ALLINVENTORYENTRIES.LIST":
            inventory_entries.append(_parse_inventory_entry(child, warnings))

    return {
        "source": {
            "importId": import_id,
            "contentHash": content_hash,
            "voucherIndex": voucher_index,
        },
        "attributes": attributes,
        "date": _text(next((c for c in voucher_el if _local(c.tag) == "DATE"), None)),
        "voucherType": _text(
            next((c for c in voucher_el if _local(c.tag) == "VOUCHERTYPENAME"), None)
        ),
        "voucherNumber": _text(
            next((c for c in voucher_el if _local(c.tag) == "VOUCHERNUMBER"), None)
        ),
        "partyLedgerName": _text(
            next((c for c in voucher_el if _local(c.tag) == "PARTYLEDGERNAME"), None)
        ),
        "narration": _text(next((c for c in voucher_el if _local(c.tag) == "NARRATION"), None)),
        "ledgerEntries": ledger_entries,
        "inventoryEntries": inventory_entries,
        "warnings": [],
    }


def _find_collection(root: Element) -> Element | None:
    if _local(root.tag) != "ENVELOPE":
        return None
    body = next((c for c in root if _local(c.tag) == "BODY"), None)
    if body is None:
        return None
    data = next((c for c in body if _local(c.tag) == "DATA"), None)
    if data is None:
        return None
    return next((c for c in data if _local(c.tag) == "COLLECTION"), None)


def _parse_tally_response(root: Element) -> dict[str, Any]:
    counters: dict[str, str] = {}
    for tag in RESPONSE_COUNTER_TAGS:
        el = next((c for c in root if _local(c.tag) == tag), None)
        if el is not None:
            counters[tag] = _text(el) or ""

    line_el = next((c for c in root if _local(c.tag) == "LINEERROR"), None)
    line_error = _text(line_el) if line_el is not None else None
    if line_error == "":
        line_error = ""

    errors_raw = counters.get("ERRORS", "0")
    try:
        errors_count = int(str(errors_raw).strip() or "0")
    except ValueError:
        errors_count = 0

    business_failed = errors_count > 0 or bool(line_error)
    return {
        "businessStatus": "failed" if business_failed else "succeeded",
        "counters": counters,
        "lineError": line_error,
    }


def normalize_document(
    root: Element,
    *,
    import_id: str,
    content_hash: str,
    preexisting_warnings: list[str] | None = None,
) -> ParsedDocument:
    warnings = list(preexisting_warnings or [])
    root_tag = _local(root.tag)

    if root_tag == "RESPONSE":
        tally = _parse_tally_response(root)
        return ParsedDocument(
            document_type="tallyResponse",
            vouchers=[],
            tally_response=tally,
            warnings=warnings,
            errors=[],
        )

    if root_tag == "ENVELOPE":
        collection = _find_collection(root)
        if collection is None:
            return ParsedDocument(
                document_type="voucherExport",
                vouchers=[],
                warnings=warnings,
                errors=["ENVELOPE is missing BODY/DATA/COLLECTION"],
            )

        vouchers: list[dict[str, Any]] = []
        voucher_index = 0
        for child in _direct_children(collection):
            if _local(child.tag) != "VOUCHER":
                _warn_unknown(
                    warnings,
                    parent_label="COLLECTION",
                    tag=_local(child.tag),
                    known={"VOUCHER"},
                )
                continue
            vouchers.append(
                _parse_voucher(
                    child,
                    import_id=import_id,
                    content_hash=content_hash,
                    voucher_index=voucher_index,
                    warnings=warnings,
                )
            )
            voucher_index += 1

        return ParsedDocument(
            document_type="voucherExport",
            vouchers=vouchers,
            warnings=warnings,
            errors=[],
        )

    raise ValueError(f"Unsupported document root: {root_tag}")
