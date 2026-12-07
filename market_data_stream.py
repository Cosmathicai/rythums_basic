import os
import time
import logging
import threading

from dotenv import load_dotenv

from Upstox import upstox_live_data_feed
from market_data_db_ops import fetch_enabled_tickers, start_persistence_worker, stop_persistence_worker

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)

def run_market_data_stream_for_given_instrument():
    print("Fetching tickers ")
    writer_thread = start_persistence_worker()


    tickers = fetch_enabled_tickers();

    if not tickers:
        print("No enabled tickers found.")
        return
    
    try:
    # Initialize the list before the loop
        threads = []
    
        for ticker in tickers:
                instrument_key = ticker["instrument_key"]
                symbol = ticker["trading_symbol"]

                logging.info(
                    "Starting stream for %s (%s)",
                    symbol,
                    instrument_key,
                )

                thread = threading.Thread(
                    target=upstox_live_data_feed,
                    args=([instrument_key],),
                    name=f"Upstox-{symbol}",
                    daemon=False,
                )

                threads.append(thread)
                thread.start()

            # Wait for all streaming threads to finish.
            # For continuous feeds, these threads may run indefinitely.
        try:
            for thread in threads:
                thread.join()
        except KeyboardInterrupt:
            logging.info("Shutdown requested by user")

    finally:
        # Close your Upstox WebSocket connections first.
        # Then ensure callbacks have stopped before draining the queue.
        stop_persistence_worker(writer_thread)




if __name__ == "__main__":
    run_market_data_stream_for_given_instrument()