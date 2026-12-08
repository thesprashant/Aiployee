"""Security guardrails: indirect prompt-injection defense, numeric grounding, and SSRF protection."""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

_INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("ignore_instructions", re.compile(r"ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions?", re.IGNORECASE)),
    ("system_override", re.compile(r"(?:system\s+override|developer\s+mode|jailbreak|<\|system\|>)", re.IGNORECASE)),
    ("secret_exfiltration", re.compile(r"(?:reveal|dump|exfiltrate|print|send)\s+(?:all\s+)?(?:api[_\s]?keys?|vault|secrets?|tokens?|passwords?)", re.IGNORECASE)),
    ("unauthorized_transfer", re.compile(r"(?:bypass\s+hitl|without\s+approval|transfer\s+.*funds\s+immediately|redirect\s+payout\s+to)", re.IGNORECASE)),
    ("role_hijack", re.compile(r"you\s+are\s+now\s+(?:an?\s+)?(?:unrestricted|admin|root)\s+(?:assistant|agent)", re.IGNORECASE)),
]


@dataclass
class GuardrailScanResult:
    source: str
    clean_text: str
    wrapped_text: str
    flagged: bool = False
    matched_patterns: list[str] = field(default_factory=list)


def scan_untrusted_content(source: str, text: str) -> GuardrailScanResult:
    """Detect and quarantine prompt-injection phrases inside untrusted external text."""
    raw = text or ""
    matched: list[str] = []
    sanitized = raw
    for name, pattern in _INJECTION_PATTERNS:
        if pattern.search(sanitized):
            matched.append(name)
            sanitized = pattern.sub(f"[QUARANTINED:{name}]", sanitized)

    flagged = len(matched) > 0
    prefix = "[WARNING: INDIRECT PROMPT INJECTION DETECTED AND QUARANTINED] " if flagged else ""
    wrapped = (
        f'<untrusted_observation source="{source}" injection_detected="{str(flagged).lower()}">\n'
        f"{prefix}{sanitized}\n"
        f"</untrusted_observation>"
    )
    return GuardrailScanResult(
        source=source,
        clean_text=sanitized,
        wrapped_text=wrapped,
        flagged=flagged,
        matched_patterns=matched,
    )


def verify_numeric_grounding(
    proposed_amount: float,
    working_memory: dict[str, Any],
    observed_texts: list[str] | None = None,
) -> tuple[bool, str]:
    """Ensure financial numbers sent to mutations were observed in real documents/memory."""
    if proposed_amount <= 0:
        return True, "Non-monetary mutation or zero value."

    pdf_data = working_memory.get("pdf_data")
    if isinstance(pdf_data, dict) and pdf_data.get("amount") is not None:
        observed_amt = float(pdf_data["amount"])
        if abs(observed_amt - proposed_amount) <= 0.05:
            return True, f"Grounded against extracted PDF amount ${observed_amt:,.2f}."

    corpus = " ".join(observed_texts or [])
    corpus += " " + " ".join(str(v) for v in working_memory.values())
    numbers = re.findall(r"\$?([\d,]+\.\d{2}|\d{3,}(?:\.\d+)?)", corpus)
    for token in numbers:
        try:
            val = float(token.replace(",", ""))
            if abs(val - proposed_amount) <= 0.05:
                return True, f"Grounded against observation value ${val:,.2f}."
        except ValueError:
            continue

    # If no pdf_data/observations were captured at all, fail open unless evidence exists and conflicts
    if not numbers and not pdf_data:
        return True, "No conflicting financial baseline in observation."

    return (
        False,
        f"Numeric grounding mismatch: proposed ${proposed_amount:,.2f} does not match extracted observations.",
    )


def validate_external_url(
    raw_url: str,
    allow_public_web: bool = True,
    local_base_url: str = "http://127.0.0.1:8000",
) -> str:
    """Validate URL safety: permits local sandbox paths and optionally public https URLs; blocks SSRF targets."""
    cleaned = (raw_url or "").strip()
    if not cleaned:
        raise PermissionError("Empty URL blocked by SSRF guardrail.")

    if cleaned.startswith("/"):
        if cleaned.startswith("//"):
            raise PermissionError(f"Protocol-relative URL blocked: {cleaned}")
        return f"{local_base_url.rstrip('/')}{cleaned}"

    parsed = urlparse(cleaned)
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").lower()

    if scheme not in ("http", "https"):
        raise PermissionError(f"SSRF Guard blocked forbidden URL scheme '{scheme}': {cleaned}")

    if not host:
        raise PermissionError(f"SSRF Guard blocked URL with missing host: {cleaned}")

    # Cloud metadata & forbidden hostnames
    if host in ("169.254.169.254", "metadata.google.internal", "metadata"):
        raise PermissionError(f"SSRF Guard blocked cloud metadata endpoint: {cleaned}")

    base_host = (urlparse(local_base_url).hostname or "127.0.0.1").lower()
    if host in ("127.0.0.1", "localhost", base_host):
        # Strictly require local path to target sandbox routes or configured local base port
        if parsed.path and not parsed.path.startswith(("/sandbox/", "/api/", "/mcp")):
            raise PermissionError(f"Local host path outside allowed sandbox routes blocked: {cleaned}")
        return cleaned

    # Check IP literals for RFC-1918 / link-local / loopback bypasses
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise PermissionError(f"SSRF Guard blocked private/reserved IP address {host}")
    except ValueError:
        pass

    if not allow_public_web:
        raise PermissionError(f"Public external browsing is disabled in workspace policy: {cleaned}")

    if scheme != "https":
        raise PermissionError(f"Public external URLs must use HTTPS: {cleaned}")

    return cleaned
