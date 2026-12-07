import os
import requests
import pandas as pd
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from dotenv import load_dotenv

load_dotenv()
SMA_PERIODS = (20, 200)



def get_live_sma(
    access_token: str,
    live_price: float,
    instrument_key: str,
):
    """
    Calculate live 20-day and 200-day SMA estimates.

    Today's live price replaces today's daily close.
    """

    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    from_date = today - timedelta(days=400)

    url = (
        f"https://api.upstox.com/v3/historical-candle/"
        f"{instrument_key}/days/1/{today}/{from_date}"
    )

    response = requests.get(
        url,
        headers={
            "Accept": "application/json",
            "Authorization": f"Bearer {access_token}",
        },
        timeout=20,
    )
    response.raise_for_status()

    candles = response.json().get("data", {}).get("candles", [])

    if not candles:
        raise ValueError("No historical daily candles returned.")

    df = pd.DataFrame(
        candles,
        columns=[
            "timestamp", "open", "high", "low",
            "close", "volume", "open_interest"
        ],
    )

    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    df["date"] = (
        df["timestamp"]
        .dt.tz_convert("Asia/Kolkata")
        .dt.date
    )
    df["close"] = pd.to_numeric(df["close"], errors="raise")

    df = (
        df.sort_values("date")
        .drop_duplicates(subset="date", keep="last")
    )

    # Exclude today's daily candle; use the supplied live price instead.
    completed_closes = df.loc[df["date"] < today, "close"]

    if len(completed_closes) < 199:
        raise ValueError(
            f"Need at least 199 completed closes; got "
            f"{len(completed_closes)}."
        )

    closes_20 = completed_closes.tail(19).tolist() + [live_price]
    closes_200 = completed_closes.tail(199).tolist() + [live_price]

    return {
        "date": today.isoformat(),
        "live_price": round(live_price, 2),
        "sma_20": round(sum(closes_20) / 20, 2),
        "sma_200": round(sum(closes_200) / 200, 2),
    }

if __name__ == "__main__":
    token = os.environ["UPSTOX_ACCESS_TOKEN"]


    result = get_live_sma(token, 25092.10, "NSE_INDEX|Nifty 50")

    print(f"Date:       {result['date']}")
    print(f"20-day SMA: {result['sma_20']}")
    print(f"200-day SMA:{result['sma_200']}")
