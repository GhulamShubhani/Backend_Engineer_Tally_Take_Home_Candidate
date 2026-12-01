from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed

from fastapi.testclient import TestClient

from tests.conftest import fixture_bytes, upload


def test_health(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"


def test_list_imports_shows_import_ids(client: TestClient) -> None:
    empty = client.get("/api/tally/imports")
    assert empty.status_code == 200
    assert empty.json() == {"items": [], "count": 0}

    created = upload(client, "01_receipt_with_allocations.xml")
    import_id = created.json()["importId"]

    listed = client.get("/api/tally/imports")
    assert listed.status_code == 200
    body = listed.json()
    assert body["count"] == 1
    assert body["items"][0]["importId"] == import_id
    assert body["items"][0]["documentType"] == "voucherExport"


def test_repeated_ledger_entries_remain_separate_and_ordered(client: TestClient) -> None:
    response = upload(client, "01_receipt_with_allocations.xml")
    assert response.status_code == 201
    import_id = response.json()["importId"]

    vouchers = client.get(f"/api/tally/imports/{import_id}/vouchers").json()
    assert vouchers["count"] == 1
    entries = vouchers["items"][0]["ledgerEntries"]
    assert len(entries) == 2
    assert entries[0]["ledgerName"] == "Demo Bank"
    assert entries[0]["amount"] == "1250.00"
    assert entries[1]["ledgerName"] == "Demo Customer"
    assert entries[1]["amount"] == "-1250.00"
    assert entries[0]["sourceTag"] == "ALLLEDGERENTRIES.LIST"
    assert entries[1]["sourceTag"] == "ALLLEDGERENTRIES.LIST"


def test_amount_values_not_overwritten_across_parents(client: TestClient) -> None:
    response = upload(client, "02_sales_invoice_nested.xml")
    assert response.status_code == 201
    import_id = response.json()["importId"]
    item = client.get(f"/api/tally/imports/{import_id}/vouchers").json()["items"][0]

    ledgers = item["ledgerEntries"]
    assert ledgers[0]["sourceTag"] == "LEDGERENTRIES.LIST"
    assert ledgers[0]["amount"] == "-118.00"
    assert ledgers[0]["billAllocations"][0]["amount"] == "-118.00"
    assert ledgers[1]["amount"] == "9.00"
    assert ledgers[2]["amount"] == "9.00"
    assert ledgers[1]["ledgerName"] == "Output CGST"
    assert ledgers[2]["ledgerName"] == "Output SGST"

    inventory = item["inventoryEntries"]
    assert len(inventory) == 1
    inv = inventory[0]
    assert inv["amount"] == "100.00"
    assert inv["batchAllocations"][0]["amount"] == "100.00"
    assert inv["accountingAllocations"][0]["amount"] == "100.00"
    assert inv["actualQty"] == "2 PCS"
    assert inv["rate"] == "50.00/PCS"
    assert inv["accountingAllocations"][0]["rateDetails"][0]["dutyHead"] == "CGST"
    assert inv["accountingAllocations"][0]["rateDetails"][0]["rate"] == "9"

    details = client.get(f"/api/tally/imports/{import_id}").json()
    assert any("PERSISTEDVIEW" in w for w in details["warnings"])


def test_duplicate_bytes_different_filename_are_idempotent(client: TestClient) -> None:
    first = upload(client, "01_receipt_with_allocations.xml", filename="a.xml")
    assert first.status_code == 201
    first_body = first.json()
    assert first_body["duplicate"] is False

    second = upload(client, "06_duplicate_receipt.xml", filename="other-name.xml")
    assert second.status_code == 200
    second_body = second.json()
    assert second_body["duplicate"] is True
    assert second_body["importId"] == first_body["importId"]

    vouchers = client.get(
        f"/api/tally/imports/{first_body['importId']}/vouchers"
    ).json()
    assert vouchers["count"] == 1
    assert len(vouchers["items"][0]["ledgerEntries"]) == 2


def test_utf16_and_illegal_control_ref_records_warning(client: TestClient) -> None:
    response = upload(client, "04_utf16_invalid_control_ref.xml")
    assert response.status_code == 201
    body = response.json()
    import_id = body["importId"]
    assert body["summary"]["warnings"] >= 1

    details = client.get(f"/api/tally/imports/{import_id}").json()
    assert details["detectedEncoding"] == "UTF-16"
    assert any("illegal XML 1.0 numeric character reference" in w for w in details["warnings"])

    vouchers = client.get(f"/api/tally/imports/{import_id}/vouchers").json()
    assert vouchers["count"] == 1
    narration = vouchers["items"][0]["narration"]
    assert "&#4;" not in (narration or "")
    assert "Recoverable control reference" in (narration or "")


def test_tally_response_business_failure_accepted(client: TestClient) -> None:
    response = upload(client, "03_tally_error_response.xml")
    assert response.status_code == 201
    body = response.json()
    assert body["documentType"] == "tallyResponse"
    assert body["status"] == "completed"
    assert body["summary"]["vouchers"] == 0

    details = client.get(f"/api/tally/imports/{body['importId']}").json()
    assert details["tallyResponse"]["businessStatus"] == "failed"
    assert details["tallyResponse"]["counters"]["ERRORS"] == "1"
    assert details["tallyResponse"]["lineError"] == "Demo ledger does not exist"

    vouchers = client.get(f"/api/tally/imports/{body['importId']}/vouchers").json()
    assert vouchers == {"items": [], "count": 0}


def test_empty_collection_completes_with_zero_vouchers(client: TestClient) -> None:
    response = upload(client, "05_empty_collection.xml")
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "completed"
    assert body["summary"]["vouchers"] == 0
    assert body["summary"]["ledgerEntries"] == 0
    assert body["summary"]["inventoryEntries"] == 0

    vouchers = client.get(f"/api/tally/imports/{body['importId']}/vouchers").json()
    assert vouchers == {"items": [], "count": 0}


def test_utf8_bom_payment_import(client: TestClient) -> None:
    response = upload(client, "07_utf8_bom_payment.xml")
    assert response.status_code == 201
    details = client.get(f"/api/tally/imports/{response.json()['importId']}").json()
    assert details["detectedEncoding"] == "UTF-8"
    vouchers = client.get(
        f"/api/tally/imports/{response.json()['importId']}/vouchers"
    ).json()
    assert vouchers["items"][0]["voucherNumber"] == "PAY-DEMO-UTF8-BOM"
    assert vouchers["items"][0]["ledgerEntries"][0]["amount"] == "-42.10"


def test_is_deemed_positive_does_not_rewrite_amount(client: TestClient) -> None:
    response = upload(client, "01_receipt_with_allocations.xml")
    item = client.get(
        f"/api/tally/imports/{response.json()['importId']}/vouchers"
    ).json()["items"][0]
    customer = item["ledgerEntries"][1]
    assert customer["isDeemedPositive"] == "Yes"
    assert customer["amount"] == "-1250.00"


def test_content_hash_is_sha256_of_exact_bytes(client: TestClient) -> None:
    import hashlib

    raw = fixture_bytes("01_receipt_with_allocations.xml")
    expected = hashlib.sha256(raw).hexdigest()
    response = upload(client, "01_receipt_with_allocations.xml")
    details = client.get(f"/api/tally/imports/{response.json()['importId']}").json()
    assert details["contentHash"] == expected


def test_concurrent_identical_uploads_produce_one_import(client: TestClient) -> None:
    raw = fixture_bytes("01_receipt_with_allocations.xml")

    def do_upload(i: int):
        files = {"file": (f"concurrent-{i}.xml", raw, "application/xml")}
        return client.post("/api/tally/imports", files=files)

    results = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(do_upload, i) for i in range(8)]
        for fut in as_completed(futures):
            results.append(fut.result())

    assert all(r.status_code in (200, 201) for r in results)
    import_ids = {r.json()["importId"] for r in results}
    assert len(import_ids) == 1
    created = [r for r in results if r.status_code == 201]
    assert len(created) == 1

    import_id = next(iter(import_ids))
    vouchers = client.get(f"/api/tally/imports/{import_id}/vouchers").json()
    assert vouchers["count"] == 1


def test_rejects_dtd(client: TestClient) -> None:
    payload = b"""<?xml version="1.0"?>
<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>
<RESPONSE><ERRORS>0</ERRORS></RESPONSE>
"""
    files = {"file": ("evil.xml", payload, "application/xml")}
    response = client.post("/api/tally/imports", files=files)
    assert response.status_code == 400
    assert response.json()["error"]["code"] in {"unsafe_xml", "xml_rejected"}
