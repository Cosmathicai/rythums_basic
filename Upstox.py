
import os
import time
import logging

from backup.trader_hunter import get_sma_base, process_tick, State
import upstox_client
from dotenv import load_dotenv

from market_data_db_ops import enqueue_tick

load_dotenv()




logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)

ACCESS_TOKEN = os.getenv("UPSTOX_ACCESS_TOKEN")

# NSE index instruments and NSE equity instruments
INSTRUMENT_KEYS = [
    "NSE_INDEX|Nifty 50",
    #"NSE_INDEX|Nifty Bank",
    #"NSE_EQ|INE002A01018",  # Reliance Industries
    #"NSE_EQ|INE467B01029",  # TCS
]

# Modes: "ltpc" for price only, "full" for market depth
MODE = "full"
levels = {...}    


# --------------------------------------------------
# Upstock integration 
# --------------------------------------------------

def upstox_live_data_feed(instrument_key):
    if not ACCESS_TOKEN:
        raise RuntimeError(
            "Set UPSTOX_ACCESS_TOKEN in your .env file"
        )

    configuration = upstox_client.Configuration()
    configuration.access_token = ACCESS_TOKEN

    api_client = upstox_client.ApiClient(configuration)

    streamer = upstox_client.MarketDataStreamerV3(
        api_client,
        instrument_key,
        MODE,
    )
    base = get_sma_base(instrument_key, ACCESS_TOKEN, unit="minutes", interval=15)
    st = State()

    def on_open():
        logging.info("Connected to Upstox Market Data Feed V3")
        logging.info("Subscribed instruments: %s", INSTRUMENT_KEYS)

    def on_message(message):
        # The SDK decodes the Protobuf feed into a Python dictionary.
        print("THIS IS THE TICK VALUE ::", message)

        ltpc = message["feeds"][INSTRUMENT_KEYS]["ltpc"]
        res = process_tick(st, time.time(), float(ltpc["ltp"]), levels, base,
                       confirm_seconds=1800)   # 2 x 15 min
        if res["long_entry_signal"] or res["short_entry_signal"]:
            print("SIGNAL", res)



        
        for instrument_key, feed in message.get("feeds", {}).items():
            # LTPC-only feeds
            ltpc = feed.get("ltpc")

        # Full-feed equity instruments
        if not ltpc:
            full_feed = feed.get("fullFeed", {})
            market_feed = full_feed.get("marketFF", {})
            index_feed = full_feed.get("indexFF", {})
            ltpc = (
                market_feed.get("ltpc")
                or index_feed.get("ltpc")
            )

        if ltpc:
            enqueue_tick(instrument_key, ltpc)

    def on_error(error):
        logging.error("WebSocket error: %s", error)

    def on_close(code=None, reason=None):
        logging.warning("WebSocket connection closed")

    def on_reconnecting():
        logging.warning("Reconnecting to market data feed")

    streamer.on("open", on_open)
    streamer.on("message", on_message)
    streamer.on("error", on_error)
    streamer.on("close", on_close)
    streamer.on("reconnecting", on_reconnecting)

    # Automatically retry dropped connections.
    streamer.auto_reconnect(True, 5, 10)

    try:
        streamer.connect()

        # Keep the application running.
        while True:
            time.sleep(1)

    except KeyboardInterrupt:
        logging.info("Stopping market data subscriber")

    finally:
        streamer.disconnect()
        api_client.close()



if __name__ == "__main__":
    upstox_live_data_feed(INSTRUMENT_KEYS)
