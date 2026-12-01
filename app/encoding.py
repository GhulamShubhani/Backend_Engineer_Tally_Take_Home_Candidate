from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DecodeResult:
    text: str
    detected_encoding: str
    bom_stripped: bool


def detect_and_decode(raw: bytes) -> DecodeResult:
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        return DecodeResult(
            text=raw.decode("utf-16"),
            detected_encoding="UTF-16",
            bom_stripped=True,
        )

    if raw.startswith(b"\xef\xbb\xbf"):
        return DecodeResult(
            text=raw.decode("utf-8-sig"),
            detected_encoding="UTF-8",
            bom_stripped=True,
        )

    return DecodeResult(
        text=raw.decode("utf-8"),
        detected_encoding="UTF-8",
        bom_stripped=False,
    )
