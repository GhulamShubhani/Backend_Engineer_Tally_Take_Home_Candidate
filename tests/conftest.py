from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "Doc" / "fixtures"


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    db_path = tmp_path / "test.db"
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("TALLY_DB_PATH", str(db_path))
    monkeypatch.setenv("TALLY_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("TALLY_MAX_UPLOAD_BYTES", str(5 * 1024 * 1024))

    import app.config as config
    import app.db as db
    import app.main as main
    import app.service as service

    monkeypatch.setattr(config, "DB_PATH", db_path)
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "UPLOAD_DIR", upload_dir)
    monkeypatch.setattr(config, "MAX_UPLOAD_BYTES", 5 * 1024 * 1024)
    monkeypatch.setattr(service, "UPLOAD_DIR", upload_dir)
    monkeypatch.setattr(service, "MAX_UPLOAD_BYTES", 5 * 1024 * 1024)
    monkeypatch.setattr(db, "DB_PATH", db_path)

    with TestClient(main.app) as test_client:
        yield test_client


def fixture_bytes(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def upload(client: TestClient, name: str, filename: str | None = None):
    data = fixture_bytes(name)
    files = {"file": (filename or name, data, "application/xml")}
    return client.post("/api/tally/imports", files=files)
