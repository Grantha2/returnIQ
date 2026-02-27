"""
reason_normalizer.py
--------------------
Unified reason normalization: exact map -> keyword rules -> fuzzy fallback.

Consolidates logic previously split between synthetic/seed_mappings.py
(RAW_REASON_MAP) and etl/upload_handler.py (_REASON_KEYWORDS).
"""

import difflib

from synthetic.seed_mappings import RAW_REASON_MAP

# Tier 2: keyword substring rules (canonical source, moved from upload_handler)
_REASON_KEYWORDS: dict[str, list[str]] = {
    "Fit":              ["size", "fit", "small", "big", "tight", "loose", "short", "long"],
    "Defect":           ["defect", "broken", "damage", "crack", "fault", "malfunction",
                         "stopped working"],
    "Not as described": ["expected", "described", "different", "color", "look", "photo",
                         "listing"],
    "Changed mind":     ["changed", "mind", "no longer", "mistake", "order by mistake",
                         "gifting"],
    "Shipping damage":  ["shipping", "transit", "crushed", "package", "arrived broken"],
}

# Pre-compute known raw reasons for fuzzy matching (Tier 3 candidates)
_KNOWN_RAW_REASONS: list[str] = list(RAW_REASON_MAP.keys())


def normalize(raw: str) -> str:
    """
    Normalize a single raw return reason string.

    Tier 1: Exact lookup in RAW_REASON_MAP (case-insensitive).
    Tier 2: Keyword substring matching via _REASON_KEYWORDS.
    Tier 3: Fuzzy match via difflib.get_close_matches (cutoff=0.6).
    Default: "Other"
    """
    if not raw or not isinstance(raw, str):
        return "Other"

    low = raw.strip().lower()

    # Tier 1: exact match
    if low in RAW_REASON_MAP:
        return RAW_REASON_MAP[low]

    # Tier 2: keyword substring
    for normalized, keywords in _REASON_KEYWORDS.items():
        if any(kw in low for kw in keywords):
            return normalized

    # Tier 3: fuzzy match against known raw reasons
    matches = difflib.get_close_matches(low, _KNOWN_RAW_REASONS, n=1, cutoff=0.6)
    if matches:
        return RAW_REASON_MAP[matches[0]]

    return "Other"


def normalize_batch(reasons: list[str]) -> list[str]:
    """Normalize a list of raw reason strings."""
    return [normalize(r) for r in reasons]
