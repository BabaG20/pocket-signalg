"""Structured REAL and OTC instrument registry for PocketSignalG.

Replaces fragile HTML scraping inside server.py so both the web dashboard and
Android APK share a single canonical instrument universe.
Availability of live candles still depends strictly on verified broker data.
"""
from __future__ import annotations
from typing import Any

REAL_INSTRUMENTS: list[dict[str, Any]] = [
    {"symbol": "EURUSD", "display_name": "EUR/USD", "market_type": "REAL", "base": "EUR", "quote": "USD", "default_payout": 82.0},
    {"symbol": "GBPUSD", "display_name": "GBP/USD", "market_type": "REAL", "base": "GBP", "quote": "USD", "default_payout": 80.0},
    {"symbol": "USDJPY", "display_name": "USD/JPY", "market_type": "REAL", "base": "USD", "quote": "JPY", "default_payout": 80.0},
    {"symbol": "AUDUSD", "display_name": "AUD/USD", "market_type": "REAL", "base": "AUD", "quote": "USD", "default_payout": 78.0},
    {"symbol": "USDCAD", "display_name": "USD/CAD", "market_type": "REAL", "base": "USD", "quote": "CAD", "default_payout": 78.0},
    {"symbol": "USDCHF", "display_name": "USD/CHF", "market_type": "REAL", "base": "USD", "quote": "CHF", "default_payout": 77.0},
    {"symbol": "NZDUSD", "display_name": "NZD/USD", "market_type": "REAL", "base": "NZD", "quote": "USD", "default_payout": 76.0},
    {"symbol": "EURGBP", "display_name": "EUR/GBP", "market_type": "REAL", "base": "EUR", "quote": "GBP", "default_payout": 79.0},
    {"symbol": "EURJPY", "display_name": "EUR/JPY", "market_type": "REAL", "base": "EUR", "quote": "JPY", "default_payout": 80.0},
    {"symbol": "GBPJPY", "display_name": "GBP/JPY", "market_type": "REAL", "base": "GBP", "quote": "JPY", "default_payout": 81.0},
    {"symbol": "BTCUSD", "display_name": "BTC/USD", "market_type": "REAL", "base": "BTC", "quote": "USD", "default_payout": 75.0},
    {"symbol": "ETHUSD", "display_name": "ETH/USD", "market_type": "REAL", "base": "ETH", "quote": "USD", "default_payout": 74.0},
]

OTC_INSTRUMENTS: list[dict[str, Any]] = [
    {"symbol": "EURUSD_otc", "display_name": "EUR/USD OTC", "market_type": "OTC", "base": "EUR", "quote": "USD", "default_payout": 92.0},
    {"symbol": "GBPUSD_otc", "display_name": "GBP/USD OTC", "market_type": "OTC", "base": "GBP", "quote": "USD", "default_payout": 92.0},
    {"symbol": "USDJPY_otc", "display_name": "USD/JPY OTC", "market_type": "OTC", "base": "USD", "quote": "JPY", "default_payout": 92.0},
    {"symbol": "AUDUSD_otc", "display_name": "AUD/USD OTC", "market_type": "OTC", "base": "AUD", "quote": "USD", "default_payout": 91.0},
    {"symbol": "USDCAD_otc", "display_name": "USD/CAD OTC", "market_type": "OTC", "base": "USD", "quote": "CAD", "default_payout": 90.0},
    {"symbol": "USDCHF_otc", "display_name": "USD/CHF OTC", "market_type": "OTC", "base": "USD", "quote": "CHF", "default_payout": 90.0},
    {"symbol": "NZDUSD_otc", "display_name": "NZD/USD OTC", "market_type": "OTC", "base": "NZD", "quote": "USD", "default_payout": 89.0},
    {"symbol": "AUDCAD_otc", "display_name": "AUD/CAD OTC", "market_type": "OTC", "base": "AUD", "quote": "CAD", "default_payout": 90.0},
    {"symbol": "AUDCHF_otc", "display_name": "AUD/CHF OTC", "market_type": "OTC", "base": "AUD", "quote": "CHF", "default_payout": 89.0},
    {"symbol": "AUDJPY_otc", "display_name": "AUD/JPY OTC", "market_type": "OTC", "base": "AUD", "quote": "JPY", "default_payout": 90.0},
    {"symbol": "CADCHF_otc", "display_name": "CAD/CHF OTC", "market_type": "OTC", "base": "CAD", "quote": "CHF", "default_payout": 88.0},
    {"symbol": "CADJPY_otc", "display_name": "CAD/JPY OTC", "market_type": "OTC", "base": "CAD", "quote": "JPY", "default_payout": 89.0},
    {"symbol": "CHFJPY_otc", "display_name": "CHF/JPY OTC", "market_type": "OTC", "base": "CHF", "quote": "JPY", "default_payout": 88.0},
    {"symbol": "EURAUD_otc", "display_name": "EUR/AUD OTC", "market_type": "OTC", "base": "EUR", "quote": "AUD", "default_payout": 90.0},
    {"symbol": "EURCAD_otc", "display_name": "EUR/CAD OTC", "market_type": "OTC", "base": "EUR", "quote": "CAD", "default_payout": 89.0},
    {"symbol": "EURCHF_otc", "display_name": "EUR/CHF OTC", "market_type": "OTC", "base": "EUR", "quote": "CHF", "default_payout": 88.0},
    {"symbol": "EURGBP_otc", "display_name": "EUR/GBP OTC", "market_type": "OTC", "base": "EUR", "quote": "GBP", "default_payout": 90.0},
    {"symbol": "EURJPY_otc", "display_name": "EUR/JPY OTC", "market_type": "OTC", "base": "EUR", "quote": "JPY", "default_payout": 91.0},
    {"symbol": "GBPAUD_otc", "display_name": "GBP/AUD OTC", "market_type": "OTC", "base": "GBP", "quote": "AUD", "default_payout": 90.0},
    {"symbol": "GBPCAD_otc", "display_name": "GBP/CAD OTC", "market_type": "OTC", "base": "GBP", "quote": "CAD", "default_payout": 89.0},
    {"symbol": "GBPCHF_otc", "display_name": "GBP/CHF OTC", "market_type": "OTC", "base": "GBP", "quote": "CHF", "default_payout": 88.0},
    {"symbol": "GBPJPY_otc", "display_name": "GBP/JPY OTC", "market_type": "OTC", "base": "GBP", "quote": "JPY", "default_payout": 91.0},
    {"symbol": "NZDJPY_otc", "display_name": "NZD/JPY OTC", "market_type": "OTC", "base": "NZD", "quote": "JPY", "default_payout": 88.0},
]

ALL_INSTRUMENTS: list[dict[str, Any]] = REAL_INSTRUMENTS + OTC_INSTRUMENTS
_BY_SYMBOL: dict[str, dict[str, Any]] = {x["symbol"].lower(): x for x in ALL_INSTRUMENTS}


def market_type_for(symbol: str) -> str:
    return "OTC" if "otc" in (symbol or "").lower() else "REAL"


def get_instrument(symbol: str) -> dict[str, Any] | None:
    return _BY_SYMBOL.get((symbol or "").strip().lower())


def currencies_for(symbol: str) -> list[str]:
    """Safely extract 3-letter base/quote currencies from EURUSD, EUR/USD, or EURUSD_otc."""
    clean = (symbol or "").upper()
    for suffix in ("_OTC", "-OTC", " OTC"):
        if clean.endswith(suffix):
            clean = clean[: -len(suffix)]
    letters = "".join(ch for ch in clean if ch.isalpha())
    if len(letters) >= 6:
        return [letters[:3], letters[3:6]]
    if letters:
        return [letters]
    return []


def display_name_for(symbol: str) -> str:
    found = get_instrument(symbol)
    if found:
        return found["display_name"]
    cur = currencies_for(symbol)
    base_name = f"{cur[0]}/{cur[1]}" if len(cur) == 2 else symbol
    return f"{base_name} OTC" if market_type_for(symbol) == "OTC" and "otc" not in base_name.lower() else base_name
