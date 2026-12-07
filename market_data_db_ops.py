
import os
import logging
import queue

import psycopg
from psycopg.rows import dict_row
from dotenv import load_dotenv
from datetime import datetime, timezone
tick_queue = queue.Queue(maxsize=100_000)
import threading

STOP = object()

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)

DB_CONFIG = {
    "host": os.getenv("DB_HOST", "localhost"),
    "port": os.getenv("DB_PORT", "5432"),
    "dbname": os.getenv("DB_NAME", "market_data"),
    "user": os.getenv("DB_USER", "postgres"),
    "password": os.getenv("DB_PASSWORD"),
}

def fetch_enabled_tickers():
    """Fetch enabled ticker configurations from PostgreSQL."""

    query = """
        SELECT
            id,
            exchange,
            trading_symbol,
            instrument_key,
            instrument_type,
            subscription_mode,
            instrument_id,
            enabled
        FROM ticker_config
        WHERE enabled = 1
        ORDER BY id;
    """

    try:
        with psycopg.connect(
            **DB_CONFIG,
            row_factory=dict_row,
            connect_timeout=5,
        ) as conn:
            with conn.cursor() as cur:
                cur.execute(query)
                tickers = cur.fetchall()

        logging.info("Fetched %d enabled tickers", len(tickers))
        return tickers

    except psycopg.Error:
        logging.exception("Failed to fetch tickers from PostgreSQL")
        raise

def persist_ticks():
    """Single database writer with batched inserts."""
    insert_sql = """
        INSERT INTO market_ticks (
            instrument_key,
            ltp,
            last_trade_time,
            last_trade_quantity,
            close_price,
            received_at
        )
        VALUES (
            %s, %s, %s, %s, %s, %s
        )
    """

    batch_size = 500

    try:
        with psycopg.connect(**DB_CONFIG) as conn:
            while True:
                item = tick_queue.get()

                if item is STOP:
                    tick_queue.task_done()
                    break

                batch = [item]

                while len(batch) < batch_size:
                    try:
                        next_item = tick_queue.get_nowait()
                    except queue.Empty:
                        break

                    if next_item is STOP:
                        # Stop after flushing this batch.
                        tick_queue.task_done()
                        batch.append(STOP)
                        break

                    batch.append(next_item)

                records = [row for row in batch if row is not STOP]

                try:
                    with conn.cursor() as cur:
                        cur.executemany(insert_sql, records)
                    conn.commit()
                except Exception:
                    conn.rollback()
                    logging.exception(
                        "Failed to persist a batch of %d ticks",
                        len(records),
                    )
                    # Production code should retry or send failed
                    # batches to a durable recovery mechanism.
                finally:
                    for _ in records:
                        tick_queue.task_done()

                if STOP in batch:
                    break

    except Exception:
        logging.exception("Tick persistence worker failed")


def enqueue_tick(instrument_key, ltpc):
    """Convert one decoded LTPC update into a database row."""
    if ltpc.get("ltp") is None:
        return

    trade_time = ltpc.get("ltt")
    parsed_trade_time = (
        datetime.fromtimestamp(
            int(trade_time) / 1000,
            tz=timezone.utc,
        )
        if trade_time
        else None
    )

    row = (
        instrument_key,
        ltpc["ltp"],
        parsed_trade_time,
        int(ltpc["ltq"]) if ltpc.get("ltq") else None,
        ltpc.get("cp"),
        datetime.now(timezone.utc),
    )

    try:
        tick_queue.put(row, timeout=1)
    except queue.Full:
        logging.error("Tick queue full; tick was not persisted")

def start_persistence_worker():
    thread = threading.Thread(
        target=persist_ticks,
        name="TickPersistenceWorker",
        daemon=False,
    )
    thread.start()
    return thread


def stop_persistence_worker(thread):
    tick_queue.put(STOP)
    thread.join()

def main():
    tickers = fetch_enabled_tickers()

    if not tickers:
        print("No enabled tickers found.")
        return

    print(
        f"{'ID':<5} {'SYMBOL':<15} "
        f"{'INSTRUMENT KEY':<30} {'MODE':<10}"
    )

    for ticker in tickers:
        print(
            f"{ticker['id']:<5} "
            f"{ticker['trading_symbol']:<15} "
            f"{ticker['instrument_key']:<30} "
            f"{ticker['subscription_mode']:<10}"
        )


if __name__ == "__main__":
    main()