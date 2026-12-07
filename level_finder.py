
import os
from datetime import date, datetime, timedelta, time
from zoneinfo import ZoneInfo
from urllib.parse import quote
import logging


import requests
from dotenv import load_dotenv

from level_for_instruments_db import insert_level
from market_data_db_ops import fetch_enabled_tickers

load_dotenv()

logger = logging.getLogger(__name__)


IST = ZoneInfo("Asia/Kolkata")
BASE_URL = "https://api.upstox.com/v3/historical-candle"


def run_get_previous_day_high_low_and_today_open_for_all_configured_tickers():
    tickers = fetch_enabled_tickers();
    
    if not tickers:
        print("No enabled tickers found.")
        return
    for ticker in tickers:
        instrument_key = ticker["instrument_key"]
        symbol = ticker["trading_symbol"]
        instrument_mst_id = ticker['instrument_id'];
        result = get_previous_day_high_low_and_today_open(instrument_key,symbol,instrument_mst_id)
        new_id, created_at = insert_level(result)
        print(f"Saved level id={new_id} at {created_at}")

def get_previous_day_high_low_and_today_open(instrument_key, symbol,instrument_mst_id):
    """
    Fetch the previous trading day's high/low and today's opening price
    (open of the first 5-minute candle) using Upstox V3.

    Returns a dict with the prices and dates, or None if today's
    opening candle is not available yet (pre-market, holiday, halted stock).
    """

    token = os.getenv("UPSTOX_ACCESS_TOKEN")
    if not token:
        raise ValueError("UPSTOX_ACCESS_TOKEN is missing in .env")

    today = datetime.now(IST).date()
    from_date = today - timedelta(days=15)

    encoded_key = quote(instrument_key, safe="")
    headers = {
        "Accept": "application/json",
        "Authorization": f"Bearer {token}",
    }

    def fetch_candles(url):
        response = requests.get(url, headers=headers, timeout=15)
        response.raise_for_status()

        payload = response.json()
        if payload.get("status") != "success":
            raise RuntimeError(f"Upstox API error: {payload}")

        return payload.get("data", {}).get("candles", [])

    # ------------------------------------------------------------------
    # 1. Fetch today's 5-minute intraday candles FIRST.
    #    Candle format: [timestamp, open, high, low, close, volume, OI]
    # ------------------------------------------------------------------
    intraday_url = f"{BASE_URL}/intraday/{encoded_key}/minutes/5"
    today_candles = fetch_candles(intraday_url)

    todays = []
    for candle in today_candles:
        ts = datetime.fromisoformat(candle[0])
        if ts.date() == today:
            todays.append((ts, candle))

    # ------------------------------------------------------------------
    # 2. No opening candle -> skip previous-day calculation entirely.
    # ------------------------------------------------------------------
    if not todays:
        logger.info(
            "No 5m opening candle yet for %s (%s); skipping.",
            symbol, instrument_key,
        )
        return None

    # Candles arrive newest-first, so pick the EARLIEST timestamp.
    first_ts, first_candle = min(todays, key=lambda item: item[0])
    today_open = float(first_candle[1])

    if first_ts.time() != time(9, 15):
        logger.warning(
            "First 5m candle for %s starts at %s, not 09:15.",
            symbol, first_ts.time(),
        )

    # ------------------------------------------------------------------
    # 3. Only now fetch historical daily candles for previous high/low.
    # ------------------------------------------------------------------
    historical_url = (
        f"{BASE_URL}/{encoded_key}/days/1/"
        f"{today.isoformat()}/{from_date.isoformat()}"
    )
    daily_candles = fetch_candles(historical_url)

    previous_candles = []
    for candle in daily_candles:
        candle_date = datetime.fromisoformat(candle[0]).date()
        if candle_date < today:
            previous_candles.append((candle_date, candle))

    if not previous_candles:
        raise RuntimeError(
            f"No previous trading-day candle found for {instrument_key}"
        )

    previous_date, previous = max(previous_candles, key=lambda item: item[0])

    return {
        "exchange": "NSE",
        "instrument_mst_id": instrument_mst_id,
        "trading_symbol": instrument_key,
        "previous_trading_date": previous_date.isoformat(),
        "previous_high": float(previous[2]),
        "previous_low": float(previous[3]),
        "today_date": today.isoformat(),
        "today_open": today_open,
        "instrument_name": symbol,
        "is_active": True,
        "is_processed": False,
    }

# def get_previous_day_high_low_and_today_open(instrument_key, symbol):
    token = os.getenv("UPSTOX_ACCESS_TOKEN")
    if not token:
        raise ValueError("UPSTOX_ACCESS_TOKEN is missing in .env")

    today = datetime.now(IST).date()
    from_date = today - timedelta(days=15)

    encoded_key = quote(instrument_key, safe="")
    headers = {
        "Accept": "application/json",
        "Authorization": f"Bearer {token}",
    }

    def fetch_candles(url):
        response = requests.get(url, headers=headers, timeout=15)
        response.raise_for_status()

        payload = response.json()
        if payload.get("status") != "success":
            raise RuntimeError(f"Upstox API error: {payload}")

        return payload.get("data", {}).get("candles", [])

    # 1. Fetch today's intraday candle FIRST.
    intraday_url = f"{BASE_URL}/intraday/{encoded_key}/days/1"
    today_candles = fetch_candles(intraday_url)

    current_candle = next(
        (
            candle for candle in today_candles
            if datetime.fromisoformat(candle[0]).date() == today
        ),
        None,
    )

    # 2. No opening candle -> skip previous-day calculation entirely.
    if current_candle is None:
        logger.info(
            "No opening candle yet for %s (%s); skipping previous-day high/low.",
            symbol, instrument_key,
        )
        return None

    # 3. Only now fetch historical data and compute previous high/low.
    historical_url = (
        f"{BASE_URL}/{encoded_key}/days/1/"
        f"{today.isoformat()}/{from_date.isoformat()}"
    )
    daily_candles = fetch_candles(historical_url)

    previous_candles = []
    for candle in daily_candles:
        candle_date = datetime.fromisoformat(candle[0]).date()
        if candle_date < today:
            previous_candles.append((candle_date, candle))

    if not previous_candles:
        raise RuntimeError(
            f"No previous trading-day candle found for {instrument_key}"
        )

    previous_date, previous = max(previous_candles, key=lambda item: item[0])

    return {
        "exchange": "NSE",
        "instrument_mst_id": "1",
        "trading_symbol": instrument_key,
        "previous_trading_date": previous_date.isoformat(),
        "previous_high": float(previous[2]),
        "previous_low": float(previous[3]),
        "today_date": today.isoformat(),
        "today_open": float(current_candle[1]),
        "instrument_name": symbol,
        "is_active": True,
        "is_processed": False,
    }


if __name__ == "__main__":
    run_get_previous_day_high_low_and_today_open_for_all_configured_tickers();
    # result = get_previous_day_high_low_and_today_open(
    #     "NSE_INDEX|Nifty 50"  # Reliance Industries
    # )
    # new_id, created_at = insert_level(result)
    # print(f"Saved level id={new_id} at {created_at}")

    # for key, value in result.items():
    #     print(f"{key}: {value}")
     
