"""Python port of the Pine Script `evaluate_rhythmus_logic()`."""

from level_for_instruments_db import fetch_pending_levels
from levels_db_ops import insert_trade_signal
import numpy as np
import pandas as pd
from decimal import Decimal


# ---- constants (from the Pine script) ----
VIBRATION_NUMBER = Decimal(0.625)
VIBRATION_SL_NUMBER = Decimal(0.45)
ENTRY_LEVEL_NUMBER_HIGH = Decimal(1.375)
ENTRY_LEVEL_NUMBER_LOW = Decimal(1.375)
EX_PRICE_FACTOR = Decimal(0.3125)
EXIT_PRICE_FACTOR = Decimal(0.3125)
# The Pine line ended with `... - ` (truncated). Set the missing term here:
# exit_Price = tradeopen + vibration * 1.3125 - (vibration * EXIT_PRICE_SUBTRACT_FACTOR)


def compute_vibration(prev_high: float, prev_low: float) -> dict:
    """vibration and its stop-loss level from the previous day's range."""
    vibration = (prev_high - prev_low) * VIBRATION_NUMBER
    vib_level_sl = vibration * VIBRATION_SL_NUMBER
    return {"vibration": vibration, "vibLevelSL": vib_level_sl}


def compute_levels(level: dict) -> dict:
    """All levels for a single day, given prev-day high/low and the day's first open."""
    v = compute_vibration(level['previous_high'], level['previous_low'])
    vibration = v["vibration"]

    base_level = lvl["today_open"];

    level1_high = base_level - vibration
    entry_price_vib_high = level1_high + vibration * ENTRY_LEVEL_NUMBER_HIGH
    ex_price = lvl["today_open"] - vibration * EX_PRICE_FACTOR

    level1_low = base_level + vibration
    entry_price_vib_low = level1_low - vibration * ENTRY_LEVEL_NUMBER_LOW
    exit_price = (
        lvl["today_open"]
        + vibration * EXIT_PRICE_FACTOR
    )

    buy_stop_loss = entry_price_vib_high - v["vibLevelSL"];
    sell_stop_loss = entry_price_vib_high + v["vibLevelSL"];


    return {
        "vibration": vibration,
        "vib_level_sl": v["vibLevelSL"],
        "todays_open": base_level,
        "buy_trade_entry": level1_high,
        "buy_trade_exit": entry_price_vib_high,
        "buy_trade_ctrl": ex_price,
        "sell_trade_entry": level1_low,
        "sell_trade_exit": entry_price_vib_low,
        "sell_trade_ctrl": exit_price,
        "sell_stop_loss": sell_stop_loss,
        "buy_stop_loss": buy_stop_loss,
        "notified": False,
        "is_active": True,
        "exchange": "NSE",
        "trading_symbol": lvl["trading_symbol"],
        "instrument_mst_id" : level['instrument_mst_id']
    }

def compute_levels_raw(prev_high: float,
                       prev_low: float,
                       trade_open: float
                       ) -> dict:
    """All levels for a single day, given prev-day high/low and the day's first open."""
    v = compute_vibration(Decimal(prev_high), Decimal(prev_low))
    vibration = v["vibration"]

    base_level = Decimal(trade_open);

    level1_high = base_level - vibration
    entry_price_vib_high = level1_high + vibration * ENTRY_LEVEL_NUMBER_HIGH
    ex_price = Decimal(trade_open) - vibration * EX_PRICE_FACTOR

    level1_low = base_level + vibration
    entry_price_vib_low = level1_low - vibration * ENTRY_LEVEL_NUMBER_LOW
    exit_price = (
        Decimal(trade_open)
        + vibration * EXIT_PRICE_FACTOR
    )

    buy_stop_loss = entry_price_vib_high - v["vibLevelSL"];
    sell_stop_loss = entry_price_vib_high + v["vibLevelSL"];

    return {
        "vibration": vibration,
        "vib_level_sl": v["vibLevelSL"],
        "todays_open": base_level,
        "buy_trade_entry": entry_price_vib_low,
        "buy_trade_exit": level1_low,
        "buy_trade_ctrl": exit_price,
        "sell_trade_entry": entry_price_vib_high,
        "sell_trade_exit": level1_high,
        "sell_trade_ctrl": ex_price,
        "sell_stop_loss":sell_stop_loss,
        "buy_stop_loss":buy_stop_loss,
        "notified": False,
        "is_active": True,
        "exchange": "NSE",
        "instrument_mst_id" : "1"
    }

def evaluate_rhythmus_logic(df: pd.DataFrame) -> pd.DataFrame:
    """
    df: intraday OHLC bars with a DatetimeIndex and columns open/high/low/close.
    Returns df with these columns added on every bar:
    prevHigh, prevLow, tradeopen, openRangeHigh, openRangeLow, vibration,
    vibLevelSL, baseLevel, level1High, entryPricevibHigh, ex_price,
    level1Low, entryPricevibLow, exit_Price
    """
    out = df.copy()
    day = out.index.normalize()

    # Daily high/low (what request.security(..., "D", high/low) represents)
    daily = out.groupby(day).agg(
        d_high=("high", "max"),
        d_low=("low", "min"),
        d_open=("open", "first"),
        first_high=("high", "first"),
        first_low=("low", "first"),
    )

    # Previous *completed* day's high/low, held constant through the current day
    daily["prevHigh"] = daily["d_high"].shift(1)
    daily["prevLow"] = daily["d_low"].shift(1)

    # First bar of the day: tradeopen and open range
    daily["tradeopen"] = daily["d_open"]
    daily["openRangeHigh"] = daily["first_high"]
    daily["openRangeLow"] = daily["first_low"]

    rows = []
    for _, r in daily.iterrows():
        if np.isnan(r["prevHigh"]):
            lv = {k: np.nan for k in (
                "vibration", "vibLevelSL", "baseLevel", "level1High",
                "entryPricevibHigh", "ex_price", "level1Low",
                "entryPricevibLow", "exit_Price")}
        else:
            lv = compute_levels(r["prevHigh"], r["prevLow"], r["tradeopen"])
        lv.update(prevHigh=r["prevHigh"], prevLow=r["prevLow"],
                  tradeopen=r["tradeopen"],
                  openRangeHigh=r["openRangeHigh"],
                  openRangeLow=r["openRangeLow"])
        rows.append(lv)

    levels = pd.DataFrame(rows, index=daily.index)
    return out.join(levels, on=pd.Series(day, index=out.index))


if __name__ == "__main__":
    # Single-day example
    #print(compute_levels_raw(prev_high=25384.80, prev_low=25142.95, trade_open=25201.90))
    # result = fetch_pending_levels();
    levels = fetch_pending_levels()
    for lvl in levels:
        print(lvl["id"], lvl["trading_symbol"], lvl["previous_high"], lvl["previous_low"], lvl["today_open"])
        print(f"{len(levels)} pending level(s)")
        row = compute_levels(lvl)
        new_id, created_at = insert_trade_signal(row)
        print(f"Inserted row id={new_id} at {created_at}")




    #Buy
    # baseLevel = today's Open (imp)
    # level1Low = 1st target (Buy target)
    # entryPricevibLow = This is the Price level to (Buy) calculate the buy signals (imp)
    # exit_Price = Control level for buy 

    #Sell
    # baseLevel = today's Open (imp)
    # level1High = 1st target (Sell target)
    # entryPricevibHigh = This is the Price level to calculate the Sell signals (imp)
    # ex_price = Control level price (From to low or Low to high depending on the trend) - Sell control level
 

