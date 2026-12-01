from __future__ import annotations

import re
from dataclasses import dataclass, field

_CHAR_REF_RE = re.compile(r"&#(x[0-9A-Fa-f]+|\d+);", re.IGNORECASE)
_XML_DECL_ENCODING_RE = re.compile(
    r"(<\?xml\b[^>]*\bencoding\s*=\s*)([\"'])([^\"']*)\2",
    re.IGNORECASE,
)


def _codepoint_from_ref(body: str) -> int:
    if body[:1].lower() == "x":
        return int(body[1:], 16)
    return int(body, 10)


def _is_illegal_xml10_char(cp: int) -> bool:
    if cp in (0x9, 0xA, 0xD):
        return False
    if 0x0 <= cp <= 0x1F:
        return True
    if 0x7F <= cp <= 0x84:
        return True
    if 0x86 <= cp <= 0x9F:
        return True
    return False


@dataclass
class SanitizeResult:
    text: str
    warnings: list[str] = field(default_factory=list)
    removed_refs: list[str] = field(default_factory=list)


def normalize_xml_declaration_encoding(text: str, encoding: str = "UTF-8") -> str:
    def repl(match: re.Match[str]) -> str:
        return f"{match.group(1)}{match.group(2)}{encoding}{match.group(2)}"

    return _XML_DECL_ENCODING_RE.sub(repl, text, count=1)


def sanitize_illegal_char_refs(text: str) -> SanitizeResult:
    removed: list[str] = []

    def repl(match: re.Match[str]) -> str:
        full = match.group(0)
        try:
            cp = _codepoint_from_ref(match.group(1))
        except ValueError:
            return full
        if _is_illegal_xml10_char(cp):
            removed.append(full)
            return ""
        return full

    cleaned = _CHAR_REF_RE.sub(repl, text)
    warnings: list[str] = []
    if removed:
        unique = sorted(set(removed))
        warnings.append(
            "Removed illegal XML 1.0 numeric character reference(s): "
            + ", ".join(unique)
            + ". Original bytes retained for investigation."
        )
    return SanitizeResult(text=cleaned, warnings=warnings, removed_refs=removed)
