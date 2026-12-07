"""
Simple Moving Average (SMA) calculator backed by the Upstox Historical Candle API (V3).

Endpoints used (https://api.upstox.com):
    GET /v3/historical-candle/{instrument_key}/{unit}/{interval}/{to_date}/{from_date}
    GET /v3/historical-candle/intraday/{instrument_key}/{unit}/{interval}

V3 supports custom intervals:  minutes (1-300), hours (1-5), days / weeks / months (1).
Candles come back newest-first as:
    [timestamp, open, high, low, close, volume, open_interest]

Calculation modes
-----------------
COMPLETED_CANDLES (default):
    SMA of the last `sma_days` *completed* candle closes. The current price is only
    compared against the SMA, never included in it.
INCLUDE_CURRENT:
    SMA of the last (`sma_days` - 1) completed closes plus `current_price`
    (i.e. the live price stands in for the still-forming candle's close).

Note: `sma_days` is the number of candles in the average. For daily candles that is
days; for a 15-minute timeframe, SMA(20) averages the last 20 fifteen-minute closes.

Authentication: pass `access_token=...` or set the UPSTOX_ACCESS_TOKEN env variable.
"""

from __future__ import annotations

import logging
import math
import os
import re
import time as _time
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from datetime import time as dtime
from enum import Enum
from typing import Any, Optional, Union
from urllib.parse import quote
from dotenv import load_dotenv



import requests
load_dotenv()

logger = logging.getLogger(__name__)

IST = timezone(timedelta(hours=5, minutes=30))
BASE_URL = "https://api.upstox.com/v3"
MAX_SMA_PERIOD = 1000

UPSTOX_ACCESS_TOKEN = os.getenv("UPSTOX_ACCESS_TOKEN")


# --------------------------------------------------------------------------- #
# Exceptions
# --------------------------------------------------------------------------- #
class UpstoxSMAError(Exception):
    """Base class for all errors raised by this module."""


class InvalidInputError(UpstoxSMAError, ValueError):
    """An input argument is missing or invalid."""


class AuthenticationError(UpstoxSMAError):
    """Access token is missing, invalid, or expired."""


class UpstoxAPIError(UpstoxSMAError):
    """The Upstox API returned an error or an unusable response."""

    def __init__(self, message: str, status_code: Optional[int] = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class InsufficientDataError(UpstoxSMAError):
    """Not enough completed candles are available to compute the SMA."""


# --------------------------------------------------------------------------- #
# Timeframe handling
# --------------------------------------------------------------------------- #
class CalculationMode(str, Enum):
    COMPLETED_CANDLES = "completed_candles"
    INCLUDE_CURRENT = "include_current"


@dataclass(frozen=True)
class Timeframe:
    """Normalised timeframe: Upstox V3 `unit` + `interval`."""

    unit: str  # minutes | hours | days | weeks | months
    interval: int

    @property
    def label(self) -> str:
        unit = self.unit[:-1] if self.interval == 1 else self.unit
        return f"{self.interval} {unit}"

    @property
    def delta(self) -> Optional[timedelta]:
        """Candle length for minute/hour timeframes, else None."""
        if self.unit == "minutes":
            return timedelta(minutes=self.interval)
        if self.unit == "hours":
            return timedelta(hours=self.interval)
        return None

    @property
    def is_intraday(self) -> bool:
        return self.unit in ("minutes", "hours")

    @property
    def chunk_days(self) -> int:
        """Max calendar days per historical request (kept slightly under API limits)."""
        if self.unit == "minutes" and self.interval <= 15:
            return 28  # API limit: 1 month
        if self.unit in ("minutes", "hours"):
            return 85  # API limit: 1 quarter
        return 3000  # days: 1 decade; weeks/months: no documented limit


_UNIT_ALIASES = {
    "minutes": {"m", "min", "mins", "minute", "minutes"},
    "hours": {"h", "hr", "hrs", "hour", "hours"},
    "days": {"d", "day", "days", "daily"},
    "weeks": {"w", "week", "weeks", "weekly"},
    "months": {"mo", "month", "months", "monthly"},
}
_INTERVAL_LIMITS = {"minutes": (1, 300), "hours": (1, 5), "days": (1, 1),
                    "weeks": (1, 1), "months": (1, 1)}
_TF_RE = re.compile(r"^(?P<n>\d+)?\s*[-_ ]?\s*(?P<u>[a-z]+)$")


def parse_timeframe(timeframe: str) -> Timeframe:
    """
    Parse strings such as '1minute', '5m', '15-minute', '1h', 'day', 'daily', '1w'.

    Raises:
        InvalidInputError: if the string is not a supported Upstox V3 timeframe.
    """
    if not isinstance(timeframe, str) or not timeframe.strip():
        raise InvalidInputError("timeframe must be a non-empty string, e.g. '5minute' or 'day'.")

    match = _TF_RE.match(timeframe.strip().lower())
    if not match:
        raise InvalidInputError(f"Unrecognised timeframe: {timeframe!r}")

    unit = next((u for u, aliases in _UNIT_ALIASES.items() if match["u"] in aliases), None)
    if unit is None:
        raise InvalidInputError(f"Unrecognised timeframe unit in {timeframe!r}")

    interval = int(match["n"]) if match["n"] else 1
    low, high = _INTERVAL_LIMITS[unit]
    if not low <= interval <= high:
        raise InvalidInputError(
            f"Interval for '{unit}' must be between {low} and {high}; got {interval}."
        )
    return Timeframe(unit=unit, interval=interval)


# --------------------------------------------------------------------------- #
# Upstox HTTP client
# --------------------------------------------------------------------------- #
class UpstoxClient:
    """Minimal authenticated client for the Upstox V3 historical-candle endpoints."""

    def __init__(
        self,
        access_token: str,
        timeout: float = 15.0,
        max_retries: int = 3,
        session: Optional[requests.Session] = None,
    ) -> None:
        if not access_token or not isinstance(access_token, str):
            raise AuthenticationError(
                "Upstox access token missing. Pass access_token or set UPSTOX_ACCESS_TOKEN."
            )
        self._timeout = timeout
        self._max_retries = max(1, max_retries)
        self._session = session or requests.Session()
        self._session.headers.update(
            {"Accept": "application/json", "Authorization": f"Bearer {access_token}"}
        )

    def _get_candles(self, path: str) -> list[list[Any]]:
        url = f"{BASE_URL}{path}"
        last_error: Optional[Exception] = None

        for attempt in range(1, self._max_retries + 1):
            try:
                resp = self._session.get(url, timeout=self._timeout)
            except requests.RequestException as exc:  # network/timeouts
                last_error = UpstoxAPIError(f"Network error calling Upstox: {exc}")
                logger.warning("Attempt %d failed: %s", attempt, exc)
            else:
                if resp.status_code == 401:
                    raise AuthenticationError("Upstox rejected the access token (401).")
                if resp.status_code == 429 or resp.status_code >= 500:
                    last_error = UpstoxAPIError(
                        f"Upstox temporary error (HTTP {resp.status_code}).", resp.status_code
                    )
                    logger.warning("Attempt %d: HTTP %d", attempt, resp.status_code)
                else:
                    return self._parse(resp)
            if attempt < self._max_retries:
                _time.sleep(2 ** (attempt - 1))

        assert last_error is not None
        raise last_error

    @staticmethod
    def _parse(resp: requests.Response) -> list[list[Any]]:
        try:
            payload = resp.json()
        except ValueError as exc:
            raise UpstoxAPIError(
                f"Non-JSON response from Upstox (HTTP {resp.status_code}).", resp.status_code
            ) from exc

        if resp.status_code >= 400 or payload.get("status") != "success":
            errors = payload.get("errors") or []
            message = "; ".join(str(e.get("message", e)) for e in errors if e) or resp.text[:200]
            raise UpstoxAPIError(f"Upstox API error (HTTP {resp.status_code}): {message}",
                                 resp.status_code)

        candles = (payload.get("data") or {}).get("candles")
        if candles is None:
            raise UpstoxAPIError("Upstox response did not contain 'data.candles'.")
        return candles

    def historical_candles(
        self, instrument_key: str, tf: Timeframe, from_date: date, to_date: date
    ) -> list[list[Any]]:
        key = quote(instrument_key, safe="")
        path = (f"/historical-candle/{key}/{tf.unit}/{tf.interval}/"
                f"{to_date.isoformat()}/{from_date.isoformat()}")
        return self._get_candles(path)

    def intraday_candles(self, instrument_key: str, tf: Timeframe) -> list[list[Any]]:
        key = quote(instrument_key, safe="")
        return self._get_candles(f"/historical-candle/intraday/{key}/{tf.unit}/{tf.interval}")


# --------------------------------------------------------------------------- #
# Candle processing
# --------------------------------------------------------------------------- #
def _parse_candles(rows: list[list[Any]]) -> dict[datetime, float]:
    """Convert raw API rows to {start_time_IST: close}, skipping malformed rows."""
    parsed: dict[datetime, float] = {}
    skipped = 0
    for row in rows:
        try:
            start = datetime.fromisoformat(str(row[0]))
            if start.tzinfo is None:
                start = start.replace(tzinfo=IST)
            close = float(row[4])
            if not math.isfinite(close):
                raise ValueError("non-finite close")
        except (IndexError, TypeError, ValueError):
            skipped += 1
            continue
        parsed[start.astimezone(IST)] = close
    if skipped:
        logger.warning("Skipped %d malformed candle rows.", skipped)
    return parsed


def _is_complete(start: datetime, tf: Timeframe, now: datetime, session_close: dtime) -> bool:
    """True if the candle beginning at `start` has fully closed as of `now`."""
    if tf.is_intraday:
        assert tf.delta is not None
        close_dt = datetime.combine(start.date(), session_close, tzinfo=IST)
        # The last candle of a session is shorter than a full interval.
        return min(start + tf.delta, close_dt) <= now
    if tf.unit == "days":
        return datetime.combine(start.date(), session_close, tzinfo=IST) <= now
    if tf.unit == "weeks":
        monday = lambda d: d - timedelta(days=d.weekday())  # noqa: E731
        return monday(start.date()) < monday(now.date())
    # months
    return (start.year, start.month) < (now.year, now.month)


def _completed_sorted(
    candles: dict[datetime, float], tf: Timeframe, now: datetime, session_close: dtime
) -> list[tuple[datetime, float]]:
    return sorted(
        ((t, c) for t, c in candles.items() if _is_complete(t, tf, now, session_close)),
        key=lambda item: item[0],
    )


def _collect_candles(
    client: UpstoxClient,
    instrument_key: str,
    tf: Timeframe,
    required: int,
    now: datetime,
    session_close: dtime,
    max_requests: int,
) -> list[tuple[datetime, float]]:
    """Fetch current-day + historical candles (newest to oldest) until `required` are completed."""
    merged: dict[datetime, float] = {}

    # Current trading day (not included in the historical endpoint).
    if tf.unit not in ("weeks", "months"):
        try:
            merged.update(_parse_candles(client.intraday_candles(instrument_key, tf)))
        except (UpstoxAPIError, AuthenticationError):
            if tf.is_intraday:  # recent candles only exist in the intraday endpoint
                raise
            logger.warning("Intraday fetch failed; continuing with historical data only.")

    window_end = now.date()
    empty_streak = 0
    for _ in range(max_requests):
        if len(_completed_sorted(merged, tf, now, session_close)) >= required:
            break
        window_start = window_end - timedelta(days=tf.chunk_days - 1)
        rows = client.historical_candles(instrument_key, tf, window_start, window_end)
        if rows:
            empty_streak = 0
            for ts, close in _parse_candles(rows).items():
                merged.setdefault(ts, close)  # dedupe; fresher intraday data wins
        else:
            empty_streak += 1
            if empty_streak >= 2:  # ran past the start of available history
                break
        window_end = window_start - timedelta(days=1)

    return _completed_sorted(merged, tf, now, session_close)


# --------------------------------------------------------------------------- #
# Validation + public API
# --------------------------------------------------------------------------- #
def _validate_inputs(sma_days: int, instrument_key: str, current_price: float) -> None:
    if isinstance(sma_days, bool) or not isinstance(sma_days, int) or not 1 <= sma_days <= MAX_SMA_PERIOD:
        raise InvalidInputError(f"sma_days must be an integer between 1 and {MAX_SMA_PERIOD}.")
    if not isinstance(instrument_key, str) or "|" not in instrument_key or not all(
        part.strip() for part in instrument_key.split("|", 1)
    ):
        raise InvalidInputError(
            "instrument_key must look like 'NSE_EQ|INE002A01018' (segment|identifier)."
        )
    if (isinstance(current_price, bool) or not isinstance(current_price, (int, float))
            or not math.isfinite(current_price) or current_price <= 0):
        raise InvalidInputError("current_price must be a positive, finite number.")


def calculate_sma(
    sma_days: int,
    timeframe: str,
    instrument_key: str,
    current_price: float,
    *,
    mode: Union[CalculationMode, str] = CalculationMode.COMPLETED_CANDLES,
    access_token: Optional[str] = None,
    market_close: dtime = dtime(15, 30),
    max_requests: int = 20,
    client: Optional[UpstoxClient] = None,
    now: Optional[datetime] = None,
) -> dict[str, Any]:
    """
    Calculate the SMA of closing prices for an instrument and compare it to the current price.

    Args:
        sma_days: Number of candles in the average (e.g. 5, 10, 20, 50, 100, 200).
        timeframe: Candle timeframe, e.g. '1minute', '5m', '15minute', '1hour', 'day'.
        instrument_key: Upstox instrument key, e.g. 'NSE_EQ|INE002A01018'.
        current_price: Current market price (LTP) of the instrument.
        mode: COMPLETED_CANDLES (default) uses completed candles only;
            INCLUDE_CURRENT replaces the forming candle with `current_price`.
        access_token: Upstox access token (defaults to env UPSTOX_ACCESS_TOKEN).
        market_close: Session close time in IST used to decide whether a candle is complete.
            Defaults to 15:30 (NSE/BSE equities); change for other exchanges (e.g. MCX).
        max_requests: Safety cap on historical API requests.
        client: Optional pre-built UpstoxClient (useful for testing).
        now: Optional current time override (timezone-aware); defaults to now in IST.

    Returns:
        Dict with instrument_key, sma_period, timeframe, current_price, sma,
        price_difference, percentage_difference, position ('ABOVE' | 'BELOW' | 'EQUAL'),
        plus calculation_mode, candles_used and last_candle_time.

    Raises:
        InvalidInputError, AuthenticationError, UpstoxAPIError, InsufficientDataError.
    """
    _validate_inputs(sma_days, instrument_key, current_price)
    tf = parse_timeframe(timeframe)
    try:
        mode = CalculationMode(mode)
    except ValueError as exc:
        raise InvalidInputError(
            f"mode must be one of {[m.value for m in CalculationMode]}."
        ) from exc

    now = (now or datetime.now(IST)).astimezone(IST)
    include_current = mode is CalculationMode.INCLUDE_CURRENT
    required = sma_days - 1 if include_current else sma_days

    window: list[tuple[datetime, float]] = []
    if required > 0:
        if client is None:
            token = access_token or os.getenv("UPSTOX_ACCESS_TOKEN", "")
            client = UpstoxClient(UPSTOX_ACCESS_TOKEN)
        completed = _collect_candles(
            client, instrument_key, tf, required, now, market_close, max_requests
        )
        if len(completed) < required:
            raise InsufficientDataError(
                f"Need {required} completed {tf.label} candles for SMA({sma_days}) "
                f"on {instrument_key}, but only {len(completed)} are available."
            )
        window = completed[-required:]

    closes = [close for _, close in window]
    if include_current:
        closes.append(float(current_price))

    sma = math.fsum(closes) / len(closes)
    diff = round(current_price - sma, 4)
    pct = round(diff / sma * 100, 4) if sma else None
    position = "ABOVE" if diff > 0 else "BELOW" if diff < 0 else "EQUAL"

    return {
        "instrument_key": instrument_key,
        "sma_period": sma_days,
        "timeframe": tf.label,
        "current_price": float(current_price),
        "sma": round(sma, 4),
        "price_difference": diff,
        "percentage_difference": pct,
        "position": position,
        "calculation_mode": mode.value,
        "candles_used": len(closes),
        "last_candle_time": window[-1][0].isoformat() if window else None,
    }


# --------------------------------------------------------------------------- #
# Example usage
# --------------------------------------------------------------------------- #
if __name__ == "__main__":
    import json

    logging.basicConfig(level=logging.INFO)
    # export UPSTOX_ACCESS_TOKEN="your_token"  (or pass access_token=... below)
    try:
        result = calculate_sma(
            sma_days=20,
            timeframe="5m",
            instrument_key="NSE_INDEX|Nifty 50",  # Reliance Industries
            current_price=25750.50,                 # replace with a live LTP
            mode=CalculationMode.COMPLETED_CANDLES,
        )
        print(json.dumps(result, indent=2))
    except UpstoxSMAError as err:
        print(f"SMA calculation failed: {err}")