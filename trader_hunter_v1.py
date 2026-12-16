import json
import os
from dotenv import load_dotenv

from db.rythums_trade_alerts_db import create_signal_if_no_active_today
from levels_db_ops import fetch_todays_signal
from upstox_sma import CalculationMode, UpstoxSMAError, calculate_sma
load_dotenv()

from backup.smas_logic import get_live_sma

token = os.environ["UPSTOX_ACCESS_TOKEN"]

# ======================================================================
# Long trade setup
# ======================================================================

def check_long_setup(price_close: float,
                     sma20: float,
                     sma200: float,
                     entry_zone: float) -> dict:
    """
    Evaluate long setup buy conditions.

    Conditions:
    1. Price close > SMA20
    2. Price close > SMA200
    3. SMA20 > SMA200
    4. Price close <= entry_zone + (price_close * 0.1%)
    """

    trend_condition = (
        price_close > sma20
        and price_close > sma200
        and sma20 > sma200
    )

    entry_condition = (
        price_close <= entry_zone + (price_close * 0.001)
    )

    buy_signal = trend_condition and entry_condition

    return {
        "buy_signal": buy_signal,
        "trend_condition": trend_condition,
        "entry_condition": entry_condition,
        "price_close": price_close,
        "sma20": sma20,
        "sma200": sma200,
        "buy_entry_zone": entry_zone,
    }

# ======================================================================
# Short trade setup
# ======================================================================

def check_short_setup(
    price_close: float,
    sma20: float,
    sma200: float,
    entry_zone: float,
) -> dict:
    """
    Evaluate short setup sell conditions.

    Conditions:
    1. Price close < SMA20
    2. Price close < SMA200
    3. SMA20 < SMA200
    4. Price close <= entry_zone - (price_close * 0.1%)
    """

    trend_condition = (
        price_close < sma20
        and price_close < sma200
        and sma20 < sma200
    )

    entry_condition = (
        price_close <= entry_zone - (price_close * 0.001)
    )

    sell_signal = trend_condition and entry_condition

    return {
        "sell_signal": sell_signal,
        "trend_condition": trend_condition,
        "entry_condition": entry_condition,
        "price_close": price_close,
        "sma20": sma20,
        "sma200": sma200,
        "sell_entry_zone": entry_zone,
    }


# ======================================================================
# 
# ======================================================================

def find_the_trade_logic(live_price: float,
                         instrument_key: str):

    # ======================================================================
    #  Calculate and fetch 20 SMA
    # ======================================================================

    result20 = {}
    try:
            result20 = calculate_sma(
                instrument_key, 
                sma_days=20,
                timeframe="5m", # Reliance Industries
                current_price=live_price,                 # replace with a live LTP
                mode=CalculationMode.COMPLETED_CANDLES,
            )
            print(json.dumps(result20, indent=2))
    except UpstoxSMAError as err:
            print(f"SMA calculation failed: {err}")

    print(" LIVE SMA20 :: " ,result20);

    # ======================================================================
    #  Calculate and fetch 200 SMA
    # ======================================================================

    result200 = {}
    try:
            result200 = calculate_sma(
                instrument_key,  # Reliance Industries
                sma_days=200,
                timeframe="5m",
                current_price=live_price,                 # replace with a live LTP
                mode=CalculationMode.COMPLETED_CANDLES,
            )
            print(json.dumps(result200, indent=2))
    except UpstoxSMAError as err:
            print(f"SMA calculation failed: {err}")
    
    print(" LIVE SMA200 :: " ,result200);

    # ======================================================================
    #  Fetch Buy entry trade value from database #TODO Store the levels in cache in order to avoid database call on each single tick
    # ======================================================================
    print(" levels for today :: " ,instrument_key);

    levels =  fetch_todays_signal(instrument_key);
    print(" levels for today :: " ,levels);


    # ======================================================================
    #  Checking Long (Buy trade) opportunity - #TODO Persist the buy trade response if the alert is true ?
    # ======================================================================

    buy_trade = check_long_setup(live_price,result20['sma'],result200['sma'],levels['buy_trade_entry']);  
    print(" Buy Opportunity + SMA  :: " ,buy_trade);

    if(buy_trade['buy_signal']):
        save_buy_alert = {
                  "instrument_id":levels['instrument_mst_id'],
                  "instrument_key": instrument_key,
                  "buy_signal": buy_trade['buy_signal'],
                  "alert_trend_type": 'BUY',
                  "trend_condition": buy_trade['trend_condition'],
                  "entry_condition": buy_trade['entry_condition'],
                  "price_close_ltp": buy_trade['price_close'],
                  "sma20": buy_trade['sma20'],
                  "sma200": buy_trade['sma200'],
                  "buy_entry_zone": buy_trade['buy_entry_zone'],
                  "sell_entry_zone": 0.00,
                  "is_active": True,
                  "is_alerted" : False
            }
        create_signal_if_no_active_today(save_buy_alert);


# ======================================================================
#  Checking Short (Sell trade) opportunity #TODO Persist the Sell trade response if the alert is true ?
# ======================================================================
    sell_trade = check_short_setup(live_price,result20['sma'],result200['sma'],levels['sell_trade_entry']); 
    print(" Sell Opportunity + SMA :: " ,sell_trade);
    if(sell_trade['sell_signal']):
        save_sell_alert = {
            "instrument_id":levels['instrument_mst_id'],
            "instrument_key": instrument_key,
            "sell_signal": sell_trade['sell_signal'],
            "alert_trend_type": 'SELL',
            "trend_condition": sell_trade['trend_condition'],
            "entry_condition": sell_trade['entry_condition'],
            "price_close_ltp": sell_trade['price_close'],
            "sma20": sell_trade['sma20'],
            "sma200": sell_trade['sma200'],
            "buy_entry_zone": 0.00,
            "sell_entry_zone": sell_trade['sell_entry_zone'],
            "is_active": True,
            "is_alerted" : False
            }
        create_signal_if_no_active_today(save_sell_alert);
        


if __name__ == "__main__":
    find_the_trade_logic(25750.50,"NSE_INDEX|Nifty 50",'NSE_INDEX|Nifty 50')