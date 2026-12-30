"""Shared helpers for distinguishing product/version identifiers from claims."""
from __future__ import annotations

import re

# Product/version identifiers are names, not statistical claims. Keep this list
# deliberately explicit; arbitrary numbers remain subject to evidence checks.
_PRODUCT_VERSION_PATTERNS = (
    r"\b(?:iOS|iPadOS|macOS|watchOS|tvOS|Android|Windows|iPhone|iPad|"
    r"MacBook|GPT|ChatGPT|Claude|Gemini|PlayStation|Xbox|Bluetooth|USB)"
    r"\s*[-:]?\s*\d+(?:[._]\d+)*(?:[A-Za-z])?\b",
    r"\bApple\s+Watch\s+Series\s+\d+(?:\s+Ultra)?\b",
    r"\bGalaxy\s+[A-Z]?\d{1,3}(?:\s+(?:Ultra|Plus|Pro|FE))?\b",
    r"\bPixel\s+\d{1,2}(?:\s+(?:Pro|XL|a))?\b",
    r"\b(?:RTX|GTX)\s*\d{3,4}(?:\s*[A-Z]{1,3})?\b",
)


def contains_quantitative_claim(value: object) -> bool:
    """Return True for numeric claims, excluding well-known product identifiers.

    This is only a lexical guard. It does not prove that a cited source actually
    supports the claim; that is the responsibility of the Evidence Ledger.
    """
    text = str(value or "")
    if not text:
        return False
    cleaned = text
    for pattern in _PRODUCT_VERSION_PATTERNS:
        cleaned = re.sub(pattern, " ", cleaned, flags=re.IGNORECASE)
    if re.search(r"\d", cleaned):
        return True
    # Russian numeric words are claims when used with a unit/multiplier.
    number_words = (
        r"один|одна|одно|одну|два|две|три|четыре|пять|шесть|семь|восемь|"
        r"девять|десять|одиннадцать|двенадцать|пятнадцать|двадцать|"
        r"тридцать|сорок|пятьдесят|сто|тысяча|тысячи|тысяч|десятки|сотни"
    )
    quantity_units = (
        r"раз(?:а|ов)?|процент(?:а|ов)?|секунд(?:а|ы)?|минут(?:а|ы)?|"
        r"час(?:а|ов)?|дн(?:я|ей)|недел(?:я|и|ь)|месяц(?:а|ев)?|"
        r"год(?:а|ов)?|шаг(?:а|ов)?|функци(?:я|и|й)|устройств(?:о|а|)"
    )
    word_claim = rf"\b(?:{number_words})\s+(?:{quantity_units})\b"
    multiplier_claim = rf"\b(?:в|на|до|за)\s+(?:{number_words})\s+раз(?:а|ов)?\b"
    compound_claim = r"\b(?:полчаса|полтора\s+часа|полторы\s+минуты|полдня|полгода|получаса)\b"
    return bool(re.search(word_claim, cleaned, flags=re.IGNORECASE)
                or re.search(multiplier_claim, cleaned, flags=re.IGNORECASE)
                or re.search(compound_claim, cleaned, flags=re.IGNORECASE))
