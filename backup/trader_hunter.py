import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Dict, Iterable, List, Optional
from urllib.parse import quote

import requests

UPSTOX_BASE = "https://api.upstox.com/v3"
UNIT_SECONDS = {"minutes": 60, "hours": 3600, "days": 86400}
SMA_PERIODS = (20, 26, 200, 224)


# ======================================================================
# 1) UPSTOX SMA FUNCTIONS (independent of the signal logic)
# ======================================================================
def fetch_candles(instrument_key: str, access_token: str, unit: str = "days",
                  interval: int = 1, bars_needed: int = 300,
                  include_intraday: bool = False) -> List[list]:
    """
    Fetch historical candles from Upstox (v3), returned oldest -> newest as
    [timestamp, open, high, low, close, volume, oi].
    unit: 'minutes' | 'hours' | 'days'
    """
    headers = {"Accept": "application/json", "Authorization": f"Bearer {access_token}"}
    key = quote(instrument_key, safe="")
    now = datetime.now(timezone.utc)
    # generous look-back so weekends/holidays/market hours still give enough bars
    per_day = {"days": 1, "hours": 7, "minutes": 375}[unit] / interval
    lookback_days = int(bars_needed / max(per_day, 0.1) * 1.8) + 10
    to_d = now.strftime("%Y-%m-%d")
    from_d = (now - timedelta(days=lookback_days)).strftime("%Y-%m-%d")

    url = f"{UPSTOX_BASE}/historical-candle/{key}/{unit}/{interval}/{to_d}/{from_d}"
    r = requests.get(url, headers=headers, timeout=15)
    r.raise_for_status()
    candles = r.json()["data"]["candles"]

    if include_intraday and unit in ("minutes", "hours"):
        r2 = requests.get(f"{UPSTOX_BASE}/historical-candle/intraday/{key}/{unit}/{interval}",
                          headers=headers, timeout=15)
        r2.raise_for_status()
        candles += r2.json()["data"]["candles"]

    # Upstox returns newest first -> sort ascending and de-duplicate
    uniq = {c[0]: c for c in candles}
    return [uniq[k] for k in sorted(uniq)]


def completed_closes(candles: List[list], unit: str, interval: int) -> List[float]:
    """Closes of fully completed candles only (drops the candle still forming)."""
    span = UNIT_SECONDS[unit] * interval
    now = time.time()
    out = []
    for c in candles:
        start = datetime.fromisoformat(c[0]).timestamp()
        if start + span <= now:
            out.append(float(c[4]))
    return out


def get_sma_base(instrument_key: str, access_token: str, unit: str = "days",
                 interval: int = 1, periods=SMA_PERIODS) -> Dict[int, float]:
    """
    For each period n returns the sum of the last (n-1) completed closes.
    Live SMA(n) on a tick = (base[n] + ltp) / n  -> the forming candle's
    close is the current price, exactly like Pine's realtime ta.sma(close, n).
    """
    candles = fetch_candles(instrument_key, access_token, unit, interval,
                            bars_needed=max(periods) + 5)
    closes = completed_closes(candles, unit, interval)
    base = {}
    for n in periods:
        if len(closes) < n - 1:
            raise ValueError(f"Need {n-1} closes for SMA{n}, got {len(closes)}")
        base[n] = sum(closes[-(n - 1):])
    return base


def live_sma(base: Dict[int, float], n: int, ltp: float) -> float:
    return (base[n] + ltp) / n


# ======================================================================
# 2) TICK STRATEGY
# ======================================================================
@dataclass
class State:
    state: int = 0            #  0 scan | 1 buy active | -1 sell active | 2 target hit | -2 SL hit
    entry: Optional[float] = None
    sl: Optional[float] = None
    tp: Optional[float] = None
    prev_price: Optional[float] = None
    pending_side: int = 0     #  1 / -1 = waiting for sustain confirmation
    pending_level: Optional[float] = None
    pending_since: Optional[float] = None   # epoch seconds of the cross tick


def process_tick(st: State, ts: float, ltp: float, levels: dict,
                 sma_base: Dict[int, float], confirm_seconds: float = 120.0) -> dict:
    """
    Process ONE tick. Mutates `st` and returns the output dict.

    ts              : tick time, epoch seconds
    ltp             : last traded price
    levels          : {'entryPricevibLow', 'entryPricevibHigh', 'vibLevelSL',
                       'exit_Price' (long TP), 'ex_price' (short TP)}
    sma_base        : output of get_sma_base()
    confirm_seconds : replaces the "2 bars must hold" rule: price must stay
                      beyond the level for this long after the cross
    """
    eL, eH = levels["entryPricevibLow"], levels["entryPricevibHigh"]
    slD = levels["vibLevelSL"]

    # SMA filters at the current tick
    s1, s2 = live_sma(sma_base, 20, ltp), live_sma(sma_base, 26, ltp)
    l1, l2 = live_sma(sma_base, 200, ltp), live_sma(sma_base, 224, ltp)
    s_top, s_bot, l_top, l_bot = max(s1, s2), min(s1, s2), max(l1, l2), min(l1, l2)
    confirm_long = ltp > max(l_top, s_top) and s1 > l1
    confirm_short = ltp < min(l_bot, s_bot) and s1 < l1

    long_sig = short_sig = 0.0

    # reset after a closed trade
    if st.state in (2, -2):
        st.state, st.entry, st.sl, st.tp = 0, None, None, None

    locked = st.state in (1, -1)
    prev = st.prev_price

    if not locked:
        if st.pending_side == 0 and prev is not None:
            # ta.crossover(price, eL) / ta.crossunder(price, eH)
            if prev <= eL < ltp and confirm_long:
                st.pending_side, st.pending_level, st.pending_since = 1, eL, ts
            elif prev >= eH > ltp and confirm_short:
                st.pending_side, st.pending_level, st.pending_since = -1, eH, ts

        elif st.pending_side == 1:
            if ltp <= st.pending_level:                 # failed to hold
                st.pending_side = 0
            elif ts - st.pending_since >= confirm_seconds:
                st.state = 1
                st.entry = st.pending_level
                st.sl = st.pending_level - slD
                st.tp = levels["exit_Price"]
                st.pending_side = 0
                long_sig = 1.0

        elif st.pending_side == -1:
            if ltp >= st.pending_level:
                st.pending_side = 0
            elif ts - st.pending_since >= confirm_seconds:
                st.state = -1
                st.entry = st.pending_level
                st.sl = st.pending_level + slD
                st.tp = levels["ex_price"]
                st.pending_side = 0
                short_sig = -1.0

    # exit check (tick level, so no SL/TP same-bar ambiguity)
    if st.state == 1:
        if ltp >= st.tp:
            st.state = 2
        elif ltp <= st.sl:
            st.state = -2
    elif st.state == -1:
        if ltp <= st.tp:
            st.state = 2
        elif ltp >= st.sl:
            st.state = -2

    st.prev_price = ltp
    return {"close": ltp, "long_entry_signal": long_sig, "short_entry_signal": short_sig,
            "active_entry": st.entry, "active_sl": st.sl, "active_tp": st.tp,
            "current_state": st.state}


def run_ticks(ticks: Iterable[dict], levels: dict, instrument_key: str,
              access_token: str, unit: str = "days", interval: int = 1,
              confirm_seconds: Optional[float] = None) -> List[dict]:
    """
    ticks: iterable of {'ts': epoch_seconds, 'ltp': price}
    `levels` may be a dict, or a callable(tick) -> dict if levels change per tick.
    Works for a recorded tick list or a live feed generator.
    """
    base = get_sma_base(instrument_key, access_token, unit, interval)
    if confirm_seconds is None:
        confirm_seconds = 2 * UNIT_SECONDS[unit] * interval   # old "2 bars"
    st, out = State(), []
    for t in ticks:
        lv = levels(t) if callable(levels) else levels
        res = process_tick(st, t["ts"], t["ltp"], lv, base, confirm_seconds)
        res["ts"] = t["ts"]
        out.append(res)
    return out


# ---- usage ----
# levels = {"entryPricevibLow": 100.0, "entryPricevibHigh": 110.0,
#           "vibLevelSL": 2.0, "exit_Price": 106.0, "ex_price": 104.0}
# res = run_ticks(my_ticks, levels, "NSE_EQ|INE848E01016", ACCESS_TOKEN,
#                 unit="minutes", interval=15)