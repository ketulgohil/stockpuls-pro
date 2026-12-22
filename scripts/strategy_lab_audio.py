"""CPU-only audio evidence extraction for Strategy Lab Phase 0.

This module is deliberately independent of ``scripts.strategy_lab_probe``.  It
uses faster-whisper (CTranslate2) on CPU with int8 quantization, keeps model
files in a private cache outside the repository, and separates raw ASR output
from human review.

Public interface::

    transcribe_evidence(source: Path, output: Path, model_name: str | None = None) -> dict

The return value follows the Phase 0 coordinator contract in
``.superpowers/sdd/00-feasibility/parallel-matrix.md``.  Raw model predictions
are written to ``output/transcript.json``; no human corrections are invented.
"""

from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
from decimal import Decimal, InvalidOperation
import hashlib
import importlib.metadata
import json
import math
import os
from pathlib import Path
import platform
import re
import resource
import sys
from tempfile import NamedTemporaryFile
import time
from typing import Any

DEFAULT_MODEL_NAME = "small"
MODEL_DIR_ENV = "STRATEGY_LAB_MODEL_DIR"
MODEL_NAME_ENV = "STRATEGY_LAB_WHISPER_MODEL"
DEFAULT_MODEL_DIR = Path(".strategy-lab-phase0") / "models"

_REPOSITORY_ROOT = Path(__file__).resolve().parents[1]

# Confidence thresholds used only to flag review items, never to rewrite text.
_LOW_AVG_LOGPROB = -1.0
_HIGH_NO_SPEECH_PROB = 0.6
_LOW_LANGUAGE_PROB = 0.6
_MODERATE_LANGUAGE_PROB = 0.9

_DIGIT_TRANSLATION = str.maketrans("०१२३४५६७८९", "0123456789")

# A number with optional Indian/Western comma grouping and an optional attached
# "k" suffix.  Digits inside words ("Nifty50") are intentionally not matched.
_NUMBER_RE = re.compile(
    r"(?<![\w])"
    r"(?P<number>[+-]?(?:\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+))"
    r"(?P<attached_k>[kK])?"
    r"(?![\w])"
)

# "1-2-3" is an indicator name, not three values.  Two-part ranges such as
# "24,500-25,000" are still extracted as two numbers.
_HYPHEN_CHAIN_RE = re.compile(
    r"(?<![\w])\d[\d,]*(?:\.\d+)?(?:[-\u2013\u2014]\d[\d,]*(?:\.\d+)?){2,}(?![\w])"
)

_CURRENCY_PREFIX_RE = re.compile(
    r"(?<![\w])(?P<label>₹|Rs\.?|INR|\$|USD|रु\.?|रुपये|रुपए|रुपया|रुपयों|डॉलर|dollars?)"
    r"\s*$",
    re.IGNORECASE,
)
_CURRENCY_SUFFIX_RE = re.compile(
    r"[\s_-]*(?P<label>रुपये|रुपए|रुपया|रुपयों|rupees?|rs\.?|inr|dollars?|usd|डॉलर)"
    r"(?![\w])",
    re.IGNORECASE,
)
_PERCENT_RE = re.compile(
    r"[\s_-]*(?:%|percent|per\s+cent|pct|प्रतिशत|फ़ीसदी|फीसदी|परसेंट)(?![\w])",
    re.IGNORECASE,
)
_MULTIPLIER_RE = re.compile(
    r"[\s_-]*(?P<label>thousands?|हज़ार|हजार|lakhs?|lacs?|लाख|crores?|cr|करोड़|"
    r"millions?|mn|मिलियन|billions?|bn|अरब|k)(?![\w])",
    re.IGNORECASE,
)

_MULTIPLIER_VALUES = {
    "k": Decimal(1000),
    "thousand": Decimal(1000),
    "thousands": Decimal(1000),
    "हज़ार": Decimal(1000),
    "हजार": Decimal(1000),
    "lakh": Decimal(100000),
    "lakhs": Decimal(100000),
    "lac": Decimal(100000),
    "lacs": Decimal(100000),
    "लाख": Decimal(100000),
    "crore": Decimal(10000000),
    "crores": Decimal(10000000),
    "cr": Decimal(10000000),
    "करोड़": Decimal(10000000),
    "million": Decimal(1000000),
    "millions": Decimal(1000000),
    "mn": Decimal(1000000),
    "मिलियन": Decimal(1000000),
    "billion": Decimal(1000000000),
    "billions": Decimal(1000000000),
    "bn": Decimal(1000000000),
    "अरब": Decimal(1000000000),
}

_UNIT_PATTERNS: tuple[tuple[str, str], ...] = (
    ("ATR", r"atr|एटीआर"),
    ("point", r"points?|pts?|पॉइंट्स?|पॉइंट"),
    ("bar", r"bars?|बार्स?"),
    ("candle", r"candles?|कैंडल्स?|कैंडल"),
    ("share", r"shares?|शेयर"),
    ("lot", r"lots?|लॉट"),
    ("quantity", r"qty|quantity|मात्रा"),
    ("second", r"seconds?|secs?|सेकंड"),
    ("minute", r"minutes?|mins?|मिनट"),
    ("hour", r"hours?|hrs?|घंटे"),
    ("day", r"days?|दिन"),
    ("week", r"weeks?|हफ्ते"),
    ("month", r"months?|महीने"),
    ("year", r"years?|साल"),
)
_UNIT_REGEXES = tuple(
    (unit, re.compile(rf"[\s_-]*(?:{pattern})(?![\w])", re.IGNORECASE))
    for unit, pattern in _UNIT_PATTERNS
)

_INDEX_PREFIX_WORDS = frozenset({"nifty", "banknifty", "s&p", "sandp", "bse", "nse"})

# Canonical trading terms.  Patterns cover English, common Hinglish spellings
# and Devanagari script.  Every reported term is the verbatim matched substring
# from the segment, so no term is invented.
_TERM_PATTERNS: tuple[tuple[str, str, bool], ...] = (
    ("bank_nifty", r"bank[\s_-]*nifty|बैंक[\s_-]*निफ्टी", False),
    ("nifty", r"nifty|निफ्टी", False),
    ("sensex", r"sensex|सेंसेक्स", False),
    ("bitcoin", r"bitcoin|btc|बिटकॉइन", False),
    ("ethereum", r"ethereum|eth|ईथरियम", False),
    ("gold", r"gold|सोना", False),
    ("silver", r"silver|चांदी|चाँदी", False),
    ("crude_oil", r"crude(?:[\s_-]*oil)?|क्रूड", False),
    ("stock", r"stocks?|shares?|equity|स्टॉक[\u0900-\u097F]*|शेयर[\u0900-\u097F]*|इक्विटी", False),
    ("market", r"markets?|bazaar|bazar|बाज़ार|बाजार", True),
    ("crypto", r"crypto(?:currency)?|क्रिप्टो[\u0900-\u097F]*", False),
    ("index", r"indices|index|इंडेक्स", False),
    ("call_option", r"call[\s_-]*option|कॉल[\s_-]*ऑप्शन", False),
    ("put_option", r"put[\s_-]*option|पुट[\s_-]*ऑप्शन", False),
    ("option", r"options?|ऑप्शन[\u0900-\u097F]*|ऑप्शंस", False),
    ("futures", r"futures?|फ्यूचर्स", False),
    ("fno", r"f\s*&\s*o", False),
    ("ipo", r"ipo|आईपीओ", False),
    ("mutual_fund", r"mutual[\s_-]*funds?|म्यूचुअल[\s_-]*फंड", False),
    ("etf", r"etf|ईटीएफ", False),
    ("buy", r"buy(?:ing|s)?|bought|kharid[\w]*|khareed[\w]*|खरीद[\u0900-\u097F]*", False),
    ("sell", r"sell(?:ing|s)?|sold|bech[\w]*|बेच[\u0900-\u097F]*", False),
    ("long", r"longs?", True),
    ("short", r"shorts?", True),
    ("bullish", r"bullish|bulls?|तेजी|tezi|teji", False),
    ("bearish", r"bearish|bears?|मंदी|mandi", False),
    ("hold", r"hold(?:ing|s)?|होल्ड", True),
    ("accumulate", r"accumulat(?:e|ing|ion)|संचय", False),
    ("profit_booking", r"profit[\s_-]*booking|book[\s_-]*profit|प्रॉफिट[\s_-]*बुकिंग", False),
    ("target", r"targets?|टारगेट|टार्गेट|लक्ष्य", False),
    ("stop_loss", r"stop[\s_-]*loss|stoploss|स्टॉप[\s_-]*लॉस|स्टॉपलॉस", False),
    ("support", r"supports?|सपोर्ट", False),
    ("resistance", r"resistance|रेजिस्टेंस|रेसिस्टेंस", False),
    ("breakout", r"break[\s_-]*out|ब्रेकआउट", False),
    ("breakdown", r"break[\s_-]*down|ब्रेकडाउन", False),
    ("retest", r"re[\s_-]*test|रीटेस्ट|रिटेस्ट", False),
    ("entry", r"entries|entry|एंट्री|एंट्रि", True),
    ("exit", r"exits?|एग्जिट|एक्जिट", True),
    ("price", r"prices?|कीमत|भाव|bhav", True),
    ("level", r"levels?|लेवल", True),
    ("range", r"ranges?|रेंज", True),
    ("zone", r"zones?|ज़ोन|जोन", False),
    ("supply_zone", r"supply[\s_-]*zone|सप्लाई[\s_-]*ज़ोन", False),
    ("demand_zone", r"demand[\s_-]*zone|डिमांड[\s_-]*ज़ोन", False),
    ("gap", r"gaps?|गैप", False),
    ("high", r"highs?|हाई", True),
    ("low", r"lows?|लो", True),
    ("open", r"open(?:ing)?|ओपन", True),
    ("close", r"clos(?:e|ed|ing)|क्लोज", True),
    ("ath", r"all[\s_-]*time[\s_-]*high|ath|ऑल[\s_-]*टाइम[\s_-]*हाई", False),
    ("week_52_high", r"52[\s_-]*week[\s_-]*high|52[\s_-]*हफ्ते[\s_-]*हाई", False),
    ("rally", r"rall(?:y|ies)|रैली", False),
    ("correction", r"corrections?|करेक्शन", False),
    ("crash", r"crash(?:es|ed)?|क्रैश", False),
    ("dip", r"dips?|डिप", False),
    ("recovery", r"recovery|रिकवरी", False),
    ("trend", r"trends?|ट्रेंड", False),
    ("uptrend", r"up[\s_-]*trend|अपट्रेंड", False),
    ("downtrend", r"down[\s_-]*trend|डाउनट्रेंड", False),
    ("momentum", r"momentum|मोमेंटम", False),
    ("sideways", r"sideways|साइडवेज", False),
    ("rsi", r"rsi|आरएसआई", False),
    ("macd", r"macd|मैकडी", False),
    ("atr", r"atr|एटीआर", False),
    ("ema", r"ema|ईएमए", False),
    ("sma", r"sma|एसएमए", False),
    ("moving_average", r"moving[\s_-]*average|मूविंग[\s_-]*एवरेज", False),
    ("vwap", r"vwap|वीडब्ल्यूपी", False),
    ("bollinger", r"bollinger(?:[\s_-]*bands?)?|बॉलिंजर", False),
    ("pivot", r"pivots?|पिवट", False),
    ("fibonacci", r"fibonacci|fib|फिबोनाची", False),
    ("divergence", r"divergence|डाइवर्जेंस", False),
    ("volume", r"volumes?|वॉल्यूम|वाल्यूम", False),
    ("indicator", r"indicators?|इंडिकेटर", False),
    ("chart", r"charts?|चार्ट", False),
    ("candle", r"candles?|कैंडल", False),
    ("doji", r"doji|डोजी", False),
    ("engulfing", r"engulfing|एनगल्फिंग", False),
    ("pattern", r"patterns?|पैटर्न", False),
    ("reversal", r"reversals?|रिवर्सल", False),
    ("structure", r"structure|स्ट्रक्चर", False),
    ("swing", r"swing|स्विंग", False),
    ("intraday", r"intraday|इंट्राडे", False),
    ("scalping", r"scalp(?:ing)?|स्कैल्पिंग", False),
    ("timeframe", r"time[\s_-]*frames?|टाइमफ्रेम", False),
    ("expiry", r"expiry|expiration|एक्सपायरी", False),
    ("risk_management", r"risk[\s_-]*management|रिस्क[\s_-]*मैनेजमेंट", False),
    ("risk_reward", r"risk[\s_-]*reward|रिस्क[\s_-]*रिवॉर्ड", False),
    ("risk", r"risks?|रिस्क|जोखिम", False),
    ("reward", r"rewards?|रिवॉर्ड", False),
    ("leverage", r"leverage|लीवरेज", False),
    ("margin", r"margin|मार्जिन", False),
    ("position", r"positions?|पोजीशन", True),
    ("lot", r"lots?|लॉट", True),
    ("quantity", r"qty|quantity|मात्रा", False),
    ("profit", r"profits?|मुनाफा|प्रॉफिट|फायदा|fayda|munafa", False),
    ("loss", r"losses?|loss|नुकसान|लॉस|nuksan", False),
)

_COMPILED_TERMS = tuple(
    (
        canonical,
        re.compile(rf"(?<!\w)(?:{pattern})(?!\w)", re.IGNORECASE | re.UNICODE),
        ambiguous,
    )
    for canonical, pattern, ambiguous in _TERM_PATTERNS
)

_AMBIGUOUS_CANONICAL = frozenset(
    {
        "long",
        "short",
        "hold",
        "range",
        "level",
        "price",
        "market",
        "lot",
        "position",
        "call",
        "put",
        "entry",
        "exit",
        "high",
        "low",
        "open",
        "close",
    }
)


def _finite_float(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _normalize_segment(segment: Mapping[str, Any]) -> dict[str, Any] | None:
    """Return a clean timestamped segment, or None when timestamps are invalid."""
    start = _finite_float(segment.get("start"))
    end = _finite_float(segment.get("end"))
    if start is None or end is None or end < start:
        return None
    text = segment.get("text")
    if text is None:
        text = ""
    normalized: dict[str, Any] = {
        "start": round(start, 3),
        "end": round(end, 3),
        "text": str(text).strip(),
    }
    for key in ("avg_logprob", "no_speech_prob", "temperature"):
        if key not in segment or segment[key] is None:
            continue
        value = _finite_float(segment[key])
        if value is not None:
            normalized[key] = value
    return normalized


def _iter_segments(segments: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for segment in segments:
        item = _normalize_segment(segment)
        if item is not None:
            normalized.append(item)
    return normalized


def _low_confidence(segment: Mapping[str, Any]) -> bool:
    avg_logprob = _finite_float(segment.get("avg_logprob"))
    no_speech_prob = _finite_float(segment.get("no_speech_prob"))
    temperature = _finite_float(segment.get("temperature"))
    if avg_logprob is not None and avg_logprob < _LOW_AVG_LOGPROB:
        return True
    if no_speech_prob is not None and no_speech_prob > _HIGH_NO_SPEECH_PROB:
        return True
    if temperature is not None and temperature > 0.0:
        return True
    return False


def _confidence_detail(segment: Mapping[str, Any]) -> str:
    parts: list[str] = []
    for key in ("avg_logprob", "no_speech_prob", "temperature"):
        value = _finite_float(segment.get(key))
        if value is not None:
            parts.append(f"{key}={value:.2f}")
    return ", ".join(parts) if parts else "confidence fields unavailable"


def extract_trading_terms(
    segments: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Extract timestamped trading terms that literally occur in segment text.

    Term timestamps are segment bounds.  ``term`` is the verbatim matched text;
    ``canonical`` is a normalized label used for grouping and review.
    """
    entries: list[tuple[float, int, int, dict[str, Any]]] = []
    for segment in _iter_segments(segments):
        text = segment["text"]
        if not text:
            continue
        low_confidence = _low_confidence(segment)
        matches: list[tuple[int, int, str, str, bool]] = []
        for canonical, regex, ambiguous in _COMPILED_TERMS:
            for match in regex.finditer(text):
                if match.start() == match.end():
                    continue
                matches.append(
                    (
                        match.start(),
                        match.end(),
                        canonical,
                        match.group(0),
                        bool(ambiguous or canonical in _AMBIGUOUS_CANONICAL),
                    )
                )

        # Longest match wins when spans overlap ("stop loss" beats "loss",
        # "bank nifty" beats "nifty").
        matches.sort(key=lambda item: (item[0], -(item[1] - item[0]), item[2]))
        selected: list[tuple[int, int, str, str, bool]] = []
        for candidate in matches:
            start, end = candidate[0], candidate[1]
            if any(
                not (end <= chosen[0] or start >= chosen[1]) for chosen in selected
            ):
                continue
            selected.append(candidate)

        for start, end, canonical, term, ambiguous in selected:
            entries.append(
                (
                    segment["start"],
                    start,
                    end,
                    {
                        "term": term,
                        "canonical": canonical,
                        "start": segment["start"],
                        "end": segment["end"],
                        "text": text,
                        "uncertain": bool(low_confidence or ambiguous),
                    },
                )
            )

    entries.sort(key=lambda item: (item[0], item[1], item[2]))
    return [entry[3] for entry in entries]


def _grouping_valid(number_text: str) -> bool:
    """Validate Western (1,234,567) or Indian (12,34,567) comma grouping."""
    if "," not in number_text:
        return True
    groups = number_text.lstrip("+-").partition(".")[0].split(",")
    if not groups or any(not group for group in groups):
        return False
    western = 1 <= len(groups[0]) <= 3 and all(
        len(group) == 3 for group in groups[1:]
    )
    indian = (
        1 <= len(groups[0]) <= 2
        and all(len(group) == 2 for group in groups[1:-1])
        and len(groups[-1]) == 3
    )
    return western or indian


def _currency_unit(label: str) -> str | None:
    cleaned = label.strip().lower().rstrip(".")
    if cleaned in {"₹", "rs", "inr", "रु", "रुपये", "रुपए", "रुपया", "रुपयों"}:
        return "INR"
    if cleaned in {"$", "usd", "dollar", "dollars", "डॉलर"}:
        return "USD"
    return None


def _multiplier_value(label: str) -> Decimal:
    return _MULTIPLIER_VALUES.get(label.strip().lower(), Decimal(1))


def _match_unit(text: str, position: int) -> tuple[str, int] | None:
    for unit, regex in _UNIT_REGEXES:
        match = regex.match(text, position)
        if match is not None:
            return unit, match.end()
    return None


def _consume_suffixes(
    text: str, position: int, *, allow_multiplier: bool
) -> tuple[int, Decimal, str | None, bool]:
    """Consume percent/currency/multiplier/unit suffixes after a number."""
    percent_match = _PERCENT_RE.match(text, position)
    if percent_match is not None:
        return percent_match.end(), Decimal(1), "percent", True

    if allow_multiplier:
        multiplier_match = _MULTIPLIER_RE.match(text, position)
        if multiplier_match is not None:
            multiplier = _multiplier_value(multiplier_match.group("label"))
            end = multiplier_match.end()
            currency_match = _CURRENCY_SUFFIX_RE.match(text, end)
            if currency_match is not None:
                return end, multiplier, _currency_unit(currency_match.group("label")), False
            unit_match = _match_unit(text, end)
            if unit_match is not None:
                unit, unit_end = unit_match
                return unit_end, multiplier, unit, False
            return end, multiplier, None, False

    currency_match = _CURRENCY_SUFFIX_RE.match(text, position)
    if currency_match is not None:
        return currency_match.end(), Decimal(1), _currency_unit(currency_match.group("label")), False

    unit_match = _match_unit(text, position)
    if unit_match is not None:
        unit, end = unit_match
        return end, Decimal(1), unit, False

    return position, Decimal(1), None, False


def _preceded_by_index_name(text: str, start: int) -> bool:
    window = text[max(0, start - 24) : start]
    match = re.search(r"([A-Za-z&]+)\s*$", window)
    if match is None:
        return False
    word = match.group(1).lower()
    return word in _INDEX_PREFIX_WORDS or word.endswith("nifty")


def _hyphen_chain_spans(text: str) -> list[tuple[int, int]]:
    return [(match.start(), match.end()) for match in _HYPHEN_CHAIN_RE.finditer(text)]


def extract_numbers(
    segments: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Extract and normalize numbers with currency, percent, multiplier and unit.

    ``value`` is the numeric magnitude (for percentages, 15% becomes 15.0 with
    ``unit == "percent"``; it is not divided by 100).  ``text`` is the verbatim
    matched expression.  Numbers without an explicit unit/currency/multiplier,
    irregular comma grouping, or low ASR confidence are flagged ``uncertain``.
    """
    entries: list[tuple[float, int, int, dict[str, Any]]] = []
    for segment in _iter_segments(segments):
        original = segment["text"]
        if not original:
            continue
        text = original.translate(_DIGIT_TRANSLATION)
        chain_spans = _hyphen_chain_spans(text)
        low_confidence = _low_confidence(segment)

        for match in _NUMBER_RE.finditer(text):
            number_start, number_end = match.span()
            if any(
                chain_start <= number_start and number_end <= chain_end
                for chain_start, chain_end in chain_spans
            ):
                continue
            if _preceded_by_index_name(text, number_start):
                continue

            number_group = match.group("number")
            if "," in number_group and not _grouping_valid(number_group):
                malformed_grouping = True
            else:
                malformed_grouping = False

            prefix_unit: str | None = None
            prefix_match = _CURRENCY_PREFIX_RE.search(
                text[max(0, number_start - 24) : number_start]
            )
            if prefix_match is not None:
                prefix_unit = _currency_unit(prefix_match.group("label"))
                full_start = max(0, number_start - 24) + prefix_match.start()
            else:
                full_start = number_start

            if match.group("attached_k"):
                end, multiplier, unit, percent = _consume_suffixes(
                    text, number_end, allow_multiplier=False
                )
                multiplier = Decimal(1000)
            else:
                end, multiplier, unit, percent = _consume_suffixes(
                    text, number_end, allow_multiplier=True
                )

            currency_conflict = False
            if prefix_unit is not None:
                if unit in {"INR", "USD"}:
                    currency_conflict = prefix_unit != unit
                elif unit is None and not percent:
                    unit = prefix_unit
                elif unit not in {"INR", "USD"}:
                    currency_conflict = True

            try:
                value = Decimal(number_group.replace(",", "")) * multiplier
            except InvalidOperation:
                continue

            explicit_unit = percent or unit is not None or multiplier != 1
            uncertain = bool(
                low_confidence
                or malformed_grouping
                or currency_conflict
                or not explicit_unit
            )
            full_text = original[full_start:end].strip()
            entries.append(
                (
                    segment["start"],
                    full_start,
                    end,
                    {
                        "text": full_text,
                        "value": float(value),
                        "unit": unit,
                        "start": segment["start"],
                        "end": segment["end"],
                        "context": original,
                        "uncertain": uncertain,
                    },
                )
            )

    entries.sort(key=lambda item: (item[0], item[1], item[2]))
    return [entry[3] for entry in entries]


def _has_devanagari(text: str) -> bool:
    return any("\u0900" <= char <= "\u097F" for char in text)


def _has_latin(text: str) -> bool:
    return any("a" <= char.lower() <= "z" for char in text)


def assess_uncertainties(
    segments: Sequence[Mapping[str, Any]],
    language: str | None,
    language_probability: float | None,
    trading_terms: Sequence[Mapping[str, Any]],
    numbers: Sequence[Mapping[str, Any]],
) -> list[str]:
    """Build explicit review notes; no uncertain value is silently promoted."""
    normalized = _iter_segments(segments)
    notes: list[str] = [
        "Raw automatic speech recognition (ASR) output; human listening and "
        "accuracy review is pending. No verified reference transcript is available."
    ]

    probability = _finite_float(language_probability)
    if probability is not None and probability < _LOW_LANGUAGE_PROB:
        notes.append(
            f"Language was auto-detected as {language!r} with probability "
            f"{probability:.2f}; Hindi/Hinglish/English code-switching may be "
            "mislabeled."
        )
    elif probability is not None and probability < _MODERATE_LANGUAGE_PROB:
        notes.append(
            f"Language was auto-detected as {language!r} with moderate probability "
            f"{probability:.2f}; verify language and script for code-switching."
        )

    texts = [segment["text"] for segment in normalized]
    joined = " ".join(texts)
    if _has_devanagari(joined) and _has_latin(joined):
        notes.append(
            "Transcript mixes Devanagari and Latin script, consistent with "
            "Hindi/Hinglish code-switching; term and number matching may be "
            "incomplete."
        )

    low_confidence = [segment for segment in normalized if _low_confidence(segment)]
    for segment in low_confidence[:8]:
        notes.append(
            f"Low ASR confidence at {segment['start']:.2f}-{segment['end']:.2f}s "
            f"({_confidence_detail(segment)}); review this segment."
        )
    if len(low_confidence) > 8:
        notes.append(
            f"{len(low_confidence) - 8} additional low-confidence segment(s) were "
            "omitted from this list; inspect the raw transcript."
        )

    for segment in normalized:
        for match in _HYPHEN_CHAIN_RE.finditer(segment["text"].translate(_DIGIT_TRANSLATION)):
            notes.append(
                f"Hyphenated numeric sequence {match.group(0)!r} at "
                f"{segment['start']:.2f}-{segment['end']:.2f}s was not normalized "
                "as a numeric value."
            )

    uncertain_numbers = [number for number in numbers if number.get("uncertain")]
    if uncertain_numbers:
        notes.append(
            f"{len(uncertain_numbers)} extracted number(s) are flagged uncertain "
            "(missing unit/currency, irregular grouping, or low ASR confidence); "
            "inspect numbers[].uncertain before use."
        )
    uncertain_terms = [term for term in trading_terms if term.get("uncertain")]
    if uncertain_terms:
        notes.append(
            f"{len(uncertain_terms)} extracted trading term(s) are flagged uncertain "
            "(ambiguous common words or low ASR confidence); inspect "
            "trading_terms[].uncertain."
        )

    if not normalized:
        notes.append(
            "No speech segments were transcribed; absence of trading terms or "
            "numbers does not prove they were not spoken."
        )
    else:
        if not trading_terms:
            notes.append(
                "No configured trading terms matched the transcript; this is a "
                "recall limitation, not evidence that no trading terms were spoken."
            )
        if not numbers:
            notes.append(
                "No numbers matched the transcript; this is a recall limitation, "
                "not evidence that no numbers were spoken."
            )

    notes.append(
        "Trading-term and number timestamps are segment bounds; word-level "
        "timestamps were not requested, so they locate the segment rather than "
        "the exact spoken moment."
    )
    return notes


def build_evidence(
    segments: Sequence[Mapping[str, Any]],
    language: str | None,
    language_probability: float | None,
    model: Mapping[str, Any],
    tool_versions: Mapping[str, Any],
    metrics: Mapping[str, Any],
    transcript_path: str = "transcript.json",
) -> dict[str, Any]:
    """Assemble the coordinator contract from synthetic or real ASR segments."""
    normalized = _iter_segments(segments)
    trading_terms = extract_trading_terms(normalized)
    numbers = extract_numbers(normalized)
    uncertainties = assess_uncertainties(
        normalized,
        language,
        language_probability,
        trading_terms,
        numbers,
    )
    duration = _finite_float(metrics.get("audio_seconds"))
    last_end = max((segment["end"] for segment in normalized), default=0)
    if duration is not None and duration - last_end > 0.5:
        uncertainties.append(
            f"No segment covers {last_end:.2f}-{duration:.2f}s; listen for "
            "silence or omitted speech."
        )
    return {
        "transcript_path": transcript_path,
        "segments": [
            {"start": segment["start"], "end": segment["end"], "text": segment["text"]}
            for segment in normalized
        ],
        "language": language,
        "language_probability": language_probability,
        "trading_terms": trading_terms,
        "numbers": numbers,
        "uncertainties": uncertainties,
        "model": dict(model),
        "tool_versions": dict(tool_versions),
        "metrics": dict(metrics),
        "human_reviewed": False,
        "human_corrections": [],
    }


def resolve_model_name(
    model_name: str | None = None,
    env: Mapping[str, str] | None = None,
) -> str:
    """Resolve an explicit model, then STRATEGY_LAB_WHISPER_MODEL, then 'small'."""
    if isinstance(model_name, str) and model_name.strip():
        return model_name.strip()
    environment = os.environ if env is None else env
    configured = environment.get(MODEL_NAME_ENV)
    if isinstance(configured, str) and configured.strip():
        return configured.strip()
    return DEFAULT_MODEL_NAME


def resolve_model_dir(env: Mapping[str, str] | None = None) -> Path:
    """Resolve the private model cache and refuse any path inside the repository."""
    environment = os.environ if env is None else env
    configured = environment.get(MODEL_DIR_ENV)
    if isinstance(configured, str) and configured.strip():
        directory = Path(configured).expanduser()
    else:
        home = environment.get("HOME")
        base = Path(home).expanduser() if isinstance(home, str) and home else Path.home()
        directory = base / DEFAULT_MODEL_DIR
    return _outside_repository(directory)


def _outside_repository(directory: Path) -> Path:
    resolved = directory.resolve()
    if resolved == _REPOSITORY_ROOT or _REPOSITORY_ROOT in resolved.parents:
        raise ValueError(
            "Strategy Lab private files must be outside the repository: "
            f"{resolved}"
        )
    return resolved


def _prepare_private_output(
    output: Path, *, allow_existing: bool = False
) -> Path:
    output = Path(output)
    output = _outside_repository(output)
    if output.is_symlink():
        raise ValueError(f"Output directory must not be a symlink: {output}")
    if output.exists():
        if not output.is_dir():
            raise FileExistsError(f"Output path is not a directory: {output}")
        if not allow_existing and any(output.iterdir()):
            raise FileExistsError("Use an empty output directory for each run")
    output.mkdir(mode=0o700, parents=True, exist_ok=True)
    output.chmod(0o700)
    return output


def package_versions() -> dict[str, str]:
    """Record versions without importing heavyweight libraries."""
    versions: dict[str, str] = {
        "python": platform.python_version(),
        "platform": platform.platform(),
    }
    distributions = (
        "faster-whisper",
        "ctranslate2",
        "av",
        "onnxruntime",
        "tokenizers",
        "huggingface-hub",
        "psutil",
        "numpy",
        "imageio-ffmpeg",
    )
    for distribution in distributions:
        try:
            versions[distribution] = importlib.metadata.version(distribution)
        except importlib.metadata.PackageNotFoundError:
            versions[distribution] = "unavailable"
    return versions


def peak_rss_bytes() -> int:
    """Return process lifetime peak RSS in bytes (macOS bytes, Linux KiB)."""
    usage = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    return usage if sys.platform == "darwin" else usage * 1024


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def decode_audio_16k_mono(source: Path, sampling_rate: int = 16000) -> Any:
    """Decode local media to a 16 kHz mono float32 waveform using PyAV.

    faster-whisper 1.2.1 calls ``av.open(..., metadata_errors="ignore")``,
    which PyAV 19.1.0 rejects with ``TypeError``.  Decoding here with the
    public PyAV resampler avoids patching the shared environment and keeps the
    dependency boundary explicit.
    """
    import av
    import numpy as np

    resampler = av.audio.resampler.AudioResampler(
        format="s16",
        layout="mono",
        rate=sampling_rate,
    )
    chunks: list[Any] = []
    with av.open(str(source), mode="r") as container:
        iterator = iter(container.decode(audio=0))
        while True:
            try:
                frame = next(iterator)
            except StopIteration:
                break
            except av.error.InvalidDataError:
                continue
            frame.pts = None
            for resampled in resampler.resample(frame):
                array = resampled.to_ndarray()
                if array.size:
                    chunks.append(array.reshape(-1))
        for resampled in resampler.resample(None):
            array = resampled.to_ndarray()
            if array.size:
                chunks.append(array.reshape(-1))
    if not chunks:
        raise ValueError(f"No decodable audio stream found in {source}")
    raw = np.concatenate(chunks)
    return raw.astype(np.float32) / 32768.0


def _snapshot_revision(snapshot: Path) -> str | None:
    if snapshot.parent.name == "snapshots":
        return snapshot.name
    return None


def _model_files_bytes(snapshot: Path) -> int:
    total = 0
    for path in snapshot.rglob("*"):
        if path.is_file():
            total += path.stat().st_size
    return total


def _ensure_model(
    model_name: str, model_dir: Path
) -> tuple[Path, str | None, float]:
    """Use only staged weights. A missing tokenizer can trigger a remote fallback."""
    local_candidate = Path(model_name).expanduser()
    if local_candidate.is_dir():
        snapshot = local_candidate
    else:
        from faster_whisper.utils import download_model

        snapshot = Path(download_model(
            model_name, cache_dir=str(model_dir), local_files_only=True
        ))
    snapshot = _outside_repository(snapshot)
    for filename in ("model.bin", "config.json", "tokenizer.json"):
        if not _outside_repository(snapshot / filename).is_file():
            raise FileNotFoundError(f"Incomplete offline model: missing {filename}")
    return snapshot, _snapshot_revision(snapshot), 0.0


def _model_metadata(
    model_name: str,
    snapshot: Path,
    revision: str | None,
    device: str,
    compute_type: str,
) -> dict[str, Any]:
    from faster_whisper import __version__ as faster_whisper_version

    model_bin = snapshot / "model.bin"
    metadata: dict[str, Any] = {
        "name": model_name,
        "device": device,
        "compute_type": compute_type,
        "version": revision or "unknown",
        "revision": revision,
        "repository": snapshot.parent.parent.name.removeprefix("models--").replace("--", "/")
        if revision else None,
        "library": "faster-whisper",
        "library_version": faster_whisper_version,
        "model_bin_sha256": _sha256_file(model_bin) if model_bin.is_file() else None,
        "model_bin_bytes": model_bin.stat().st_size if model_bin.is_file() else None,
        "model_files_bytes": _model_files_bytes(snapshot),
    }
    return metadata


def transcribe_evidence(
    source: Path,
    output: Path,
    model_name: str | None = None,
    *,
    allow_existing_output: bool = False,
) -> dict[str, Any]:
    """Transcribe a local media file on CPU and write ``output/transcript.json``.

    Missing input is rejected before any output directory is created and before
    any model is downloaded or loaded.  Raw ASR predictions are kept separate
    from human corrections, which always start empty.  ``allow_existing_output``
    is reserved for the combined Phase 0 probe sharing its private run directory;
    direct callers must use an empty directory.
    """
    started = time.perf_counter()
    source = Path(source)
    output = Path(output)

    if not source.is_file():
        raise FileNotFoundError(f"Audio source not found: {source}")

    resolved_name = resolve_model_name(model_name)
    if resolved_name.endswith(".en"):
        raise ValueError("A multilingual Whisper model is required")
    model_dir = resolve_model_dir()
    output = _prepare_private_output(
        output, allow_existing=allow_existing_output
    )

    tool_versions = package_versions()

    decode_started = time.perf_counter()
    audio_waveform = decode_audio_16k_mono(source)
    decode_seconds = time.perf_counter() - decode_started
    decoded_audio_seconds = len(audio_waveform) / 16000.0

    snapshot, revision, download_seconds = _ensure_model(resolved_name, model_dir)

    from faster_whisper import WhisperModel

    load_started = time.perf_counter()
    model = WhisperModel(
        str(snapshot),
        device="cpu",
        compute_type="int8",
        download_root=str(model_dir),
        local_files_only=True,
        num_workers=1,
    )
    load_seconds = time.perf_counter() - load_started
    if model.supported_languages == ["en"]:
        raise ValueError("A multilingual Whisper model is required")

    transcribe_started = time.perf_counter()
    segment_iterator, info = model.transcribe(
        audio_waveform,
        language=None,
        task="transcribe",
        beam_size=5,
        vad_filter=False,
        word_timestamps=False,
        condition_on_previous_text=True,
        log_progress=False,
    )
    raw_segments: list[dict[str, Any]] = []
    for segment in segment_iterator:
        raw_segments.append(
            {
                "start": round(float(segment.start), 3),
                "end": round(float(segment.end), 3),
                "text": segment.text.strip(),
                "avg_logprob": float(segment.avg_logprob),
                "no_speech_prob": float(segment.no_speech_prob),
                "temperature": (
                    float(segment.temperature)
                    if segment.temperature is not None
                    else None
                ),
            }
        )
    transcribe_seconds = time.perf_counter() - transcribe_started

    language = info.language
    language_probability = float(info.language_probability)
    audio_seconds = float(info.duration)
    if abs(audio_seconds - decoded_audio_seconds) > 0.5:
        # The decoded waveform is what the model actually saw; record both.
        audio_seconds = decoded_audio_seconds
    model_metadata = _model_metadata(
        resolved_name,
        snapshot,
        revision,
        "cpu",
        "int8",
    )

    elapsed_seconds = time.perf_counter() - started
    processing_seconds = max(0.0, elapsed_seconds - download_seconds)
    metrics: dict[str, Any] = {
        "elapsed_seconds": round(elapsed_seconds, 3),
        "peak_rss_bytes": peak_rss_bytes(),
        "output_bytes": 0,
        "model_download_seconds": round(download_seconds, 3),
        "decode_seconds": round(decode_seconds, 3),
        "load_seconds": round(load_seconds, 3),
        "transcribe_seconds": round(transcribe_seconds, 3),
        "processing_seconds": round(processing_seconds, 3),
        "audio_seconds": round(audio_seconds, 3),
        "realtime_factor": (
            round(processing_seconds / audio_seconds, 3) if audio_seconds > 0 else None
        ),
        "segment_count": len(raw_segments),
    }

    evidence = build_evidence(
        raw_segments,
        language,
        language_probability,
        model_metadata,
        tool_versions,
        metrics,
    )

    transcript_document: dict[str, Any] = {
        "schema_version": 1,
        "kind": "strategy_lab_audio_transcript",
        "raw_prediction": True,
        "human_reviewed": False,
        "human_corrections": [],
        "source": {
            "name": source.name,
            "sha256": _sha256_file(source),
            "bytes": source.stat().st_size,
        },
        "model": model_metadata,
        "tool_versions": tool_versions,
        "language": language,
        "language_probability": language_probability,
        "audio_seconds": round(audio_seconds, 3),
        "duration_after_vad": round(float(info.duration_after_vad), 3),
        "transcription_options": {
            "device": "cpu",
            "compute_type": "int8",
            "beam_size": 5,
            "vad_filter": False,
            "word_timestamps": False,
            "condition_on_previous_text": True,
            "language": None,
            "task": "transcribe",
        },
        "segments": raw_segments,
        "trading_terms": evidence["trading_terms"],
        "numbers": evidence["numbers"],
        "uncertainties": evidence["uncertainties"],
        "metrics": evidence["metrics"],
    }

    transcript_path = output / "transcript.json"
    data = b""
    for _ in range(10):
        data = (
            json.dumps(transcript_document, ensure_ascii=False, indent=2) + "\n"
        ).encode("utf-8")
        if evidence["metrics"]["output_bytes"] == len(data):
            break
        evidence["metrics"]["output_bytes"] = len(data)

    with NamedTemporaryFile(dir=output, delete=False) as temporary:
        temporary_path = Path(temporary.name)
        try:
            temporary.write(data)
            temporary.flush()
            temporary_path.chmod(0o600)
            temporary_path.replace(transcript_path)
            transcript_path.chmod(0o600)
        finally:
            temporary_path.unlink(missing_ok=True)
    return evidence


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="CPU-only Strategy Lab audio transcription evidence"
    )
    parser.add_argument("source", type=Path, help="local audio/video file")
    parser.add_argument("output", type=Path, help="output directory")
    parser.add_argument(
        "--model",
        dest="model_name",
        default=None,
        help=f"faster-whisper model (default: ${MODEL_NAME_ENV} or {DEFAULT_MODEL_NAME})",
    )
    args = parser.parse_args(argv)

    try:
        evidence = transcribe_evidence(args.source, args.output, args.model_name)
    except FileNotFoundError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    except Exception as error:  # pragma: no cover - CLI boundary
        print(f"error: {type(error).__name__}: {error}", file=sys.stderr)
        return 1

    summary = {
        "transcript_path": str(Path(args.output) / evidence["transcript_path"]),
        "model": evidence["model"],
        "language": evidence["language"],
        "language_probability": evidence["language_probability"],
        "segment_count": len(evidence["segments"]),
        "trading_term_count": len(evidence["trading_terms"]),
        "number_count": len(evidence["numbers"]),
        "metrics": evidence["metrics"],
        "uncertainties": evidence["uncertainties"],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
