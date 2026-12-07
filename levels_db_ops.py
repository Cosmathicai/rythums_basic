import psycopg2
import os
from dotenv import load_dotenv
from psycopg2.extras import RealDictCursor
from db_connection import get_db_connection



load_dotenv()


conn = psycopg2.connect(
    host=os.getenv("DB_HOST", "localhost"),
    port=os.getenv("DB_PORT", "5432"),
    dbname=os.getenv("DB_NAME", "market_data"),
    user=os.getenv("DB_USER", "postgres"),
    password=os.getenv("DB_PASSWORD"),
)


INSERT_SQL = """
    INSERT INTO level_signals (
        vibration, vib_level_sl, todays_open,
        buy_trade_entry, buy_trade_exit, buy_trade_ctrl,
        sell_trade_entry, sell_trade_exit, sell_trade_ctrl,
        sell_stop_loss, buy_stop_loss,
        notified, is_active, exchange, trading_symbol, instrument_mst_id
    )
    VALUES (
        %(vibration)s, %(vib_level_sl)s, %(todays_open)s,
        %(buy_trade_entry)s, %(buy_trade_exit)s, %(buy_trade_ctrl)s,
        %(sell_trade_entry)s, %(sell_trade_exit)s, %(sell_trade_ctrl)s,
        %(sell_stop_loss)s, %(buy_stop_loss)s,
        %(notified)s, %(is_active)s, %(exchange)s, %(trading_symbol)s, %(instrument_mst_id)s
    )
    RETURNING id, created_at;
"""


def insert_trade_signal(data: dict):
    try:
         with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(INSERT_SQL, data)
                return cur.fetchone()
    finally:
        conn.close()  # always closes, even if the insert fails


FETCH_SQL = """
    SELECT *
    FROM level_signals
    WHERE is_active = TRUE
      AND notified = FALSE
    ORDER BY created_at;
"""


def fetch_pending_signals() -> list[dict]:
    with conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(FETCH_SQL)
            return cur.fetchall()


def mark_notified(ids: list[int]):
    with conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE level_signals SET notified = TRUE WHERE id = ANY(%s)",
                (ids,),
            )

FETCH_LATEST_TODAYS_SIGNAL_SQL = """
    SELECT *
    FROM level_signals
    WHERE trading_symbol = %s
      AND created_at >= CURRENT_DATE
      AND created_at <  CURRENT_DATE + INTERVAL '1 day'
    ORDER BY created_at DESC
    LIMIT 1;
"""


def fetch_todays_signal(trading_symbol: str) -> dict | None:
    with conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(FETCH_LATEST_TODAYS_SIGNAL_SQL, (trading_symbol,))
            return cur.fetchone()

if __name__ == "__main__":
    signals = fetch_todays_signal("NSE_EQ|INE467B01029")
    print(signals)
    #print(fetch_pending_signals());
    # row = {
    #     "vibration": 25,
    #     "vib_level_sl": 10,
    #     "todays_open": 22450,
    #     "buy_trade_entry": 22500,
    #     "buy_trade_exit": 22600,
    #     "buy_trade_ctrl": 22480,
    #     "sell_trade_entry": 22400,
    #     "sell_trade_exit": 22300,
    #     "sell_trade_ctrl": 22420,
    #     "sell_stop_loss": 22520,
    #     "buy_stop_loss": 22380,
    #     "notified": True,
    #     "is_active": True,
    # }

    # new_id, created_at = insert_trade_signal(row)
    # print(f"Inserted row id={new_id} at {created_at}")