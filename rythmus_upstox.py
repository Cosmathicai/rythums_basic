"""
Upstox real-time market data streaming (WebSocket, Market Data Feed V3)

Setup:
    pip install upstox-python-sdk

Get a (daily) access token via Upstox OAuth login, then:
    export UPSTOX_ACCESS_TOKEN="your_token_here"      # Linux/Mac
    setx UPSTOX_ACCESS_TOKEN "your_token_here"        # Windows

Run:
    python upstox_stream.py
"""

import os
import sys
import time
import json
from datetime import datetime
from dotenv import load_dotenv

import upstox_client

from market_data_db_ops import fetch_enabled_tickers
load_dotenv()


ACCESS_TOKEN = os.getenv("UPSTOX_ACCESS_TOKEN")

# Instrument keys: "<SEGMENT>|<ISIN or token>". Find them in Upstox's instrument
# master file (https://assets.upstox.com/market-quote/instruments/exchange/complete.json.gz)
INSTRUMENT_KEYS = [
    "NSE_INDEX|Nifty 50",
    "NSE_INDEX|Nifty Bank",
    "NSE_EQ|INE002A01018",   # Reliance
    "NSE_EQ|INE467B01029",   # TCS
]

# Modes: "ltpc" (LTP, close, time, qty) | "full" (+ depth, OHLC, volume etc.)
#        "option_greeks" | "full_d30" (30-level depth, Plus plan)
MODE = "full"


def ts(ms=None):
    """Format an epoch-millisecond timestamp (or now) for printing."""
    if ms:
        return datetime.fromtimestamp(int(ms) / 1000).strftime("%H:%M:%S")
    return datetime.now().strftime("%H:%M:%S")


def find_the_trade_logic(ltp, instrument_key):
    """
    Called on every tick, e.g. find_the_trade_logic(25750.50, "NSE_INDEX|Nifty 50").
    Replace this stub with your own strategy. Keep it fast: it runs on the
    websocket thread, so slow work here will delay incoming ticks.
    """
    pass


def handle_feed(instrument_key, feed):
    """Extract the interesting bits from one instrument's feed entry."""
    ltpc = None

    if "ltpc" in feed:                       # ltpc mode
        ltpc = feed["ltpc"]
    elif "fullFeed" in feed:                 # full mode
        full = feed["fullFeed"]
        block = full.get("marketFF") or full.get("indexFF") or {}
        ltpc = block.get("ltpc")

        # Best bid/ask from market depth (only for tradable instruments)
        depth = block.get("marketLevel", {}).get("bidAskQuote", [])
        if depth:
            best = depth[0]
            print(f"    depth -> bid {best.get('bidP')} x {best.get('bidQ')} | "
                  f"ask {best.get('askP')} x {best.get('askQ')}")
    elif "firstLevelWithGreeks" in feed:     # option_greeks mode
        g = feed["firstLevelWithGreeks"]
        ltpc = g.get("ltpc")
        print(f"    greeks -> {g.get('optionGreeks')}")

    if ltpc:
        print(f"[{ts(ltpc.get('ltt'))}] {instrument_key:<25} "
              f"LTP={ltpc.get('ltp')}  prevClose={ltpc.get('cp')}")

        # Run the strategy on every tick
        if ltpc.get("ltp") is not None:
            try:
                find_the_trade_logic(float(ltpc["ltp"]), instrument_key)
            except Exception as e:
                print(f"[{ts()}] find_the_trade_logic error: {e}")


def on_open():
    print(f"[{ts()}] Connected. Subscribed to {len(INSTRUMENT_KEYS)} instruments in '{MODE}' mode.")


def on_message(message):
    # The SDK decodes the protobuf payload into a Python dict for you.
    msg_type = message.get("type")

    if msg_type == "market_info":
        # Sent once on connect: segment open/close status
        print(f"[{ts()}] Market status: {json.dumps(message.get('marketInfo', {}))[:200]}")
        return

    for key, feed in message.get("feeds", {}).items():
        handle_feed(key, feed)


def on_error(error):
    print(f"[{ts()}] ERROR: {error}")


def on_close(code=None, reason=None):
    print(f"[{ts()}] Connection closed (code={code}, reason={reason})")


def on_reconnecting(msg):
    print(f"[{ts()}] Reconnecting... {msg}")


def on_reconnect_stopped(msg):
    print(f"[{ts()}] Auto-reconnect stopped: {msg}")


def main():
    if not ACCESS_TOKEN:
        sys.exit("Set the UPSTOX_ACCESS_TOKEN environment variable first.")

    config = upstox_client.Configuration()
    config.access_token = ACCESS_TOKEN
    tickers = fetch_enabled_tickers()
    print(tickers)

    instrument_keys = [
        item["instrument_key"]
        for item in tickers
        if item.get("enabled") == 1
    ]
    print(instrument_keys)


    streamer = upstox_client.MarketDataStreamerV3(
        upstox_client.ApiClient(config),
        instrument_keys,
        MODE,
    )

    streamer.on("open", on_open)
    streamer.on("message", on_message)
    streamer.on("error", on_error)
    streamer.on("close", on_close)
    streamer.on("reconnecting", on_reconnecting)
    streamer.on("autoReconnectStopped", on_reconnect_stopped)

    # enable=True, retry every 5 seconds, up to 5 attempts
    streamer.auto_reconnect(True, 5, 5)

    # connect() runs the websocket in a background thread
    streamer.connect()

    try:
        # --- Optional: change subscriptions at runtime ---
        # time.sleep(10)
        # streamer.subscribe(["NSE_EQ|INE040A01034"], "ltpc")      # add HDFC Bank
        # streamer.change_mode(["NSE_EQ|INE002A01018"], "ltpc")    # switch mode
        # streamer.unsubscribe(["NSE_EQ|INE467B01029"])            # remove TCS

        while True:             # keep the main thread alive
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nStopping...")
    finally:
        streamer.disconnect()


if __name__ == "__main__":
    main()