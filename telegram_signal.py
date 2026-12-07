import os
import requests
from zoneinfo import ZoneInfo
import html

from levels_db_ops import fetch_pending_signals, mark_notified

# Set these environment variables before running:
# TELEGRAM_BOT_TOKEN = "your_bot_token"
# TELEGRAM_CHAT_ID = "@your_channel_username"
IST = ZoneInfo("Asia/Kolkata")

BOT_TOKEN = "8847622373:AAF1-rE8l1T45WALmDwXemBmRRMEGsAtU0U"
CHAT_ID = "-1004402634921"

TELEGRAM_API_URL = (
    f"https://api.telegram.org/bot8847622373:AAF1-rE8l1T45WALmDwXemBmRRMEGsAtU0U/sendMessage"
)


def send_telegram_alert(message: str) -> bool:
    """Send an alert to a Telegram channel."""
    payload = {
        "chat_id": CHAT_ID,
        "text": message,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    try:
        resp = requests.post(TELEGRAM_API_URL, json=payload, timeout=10)
        resp.raise_for_status()
        return True
    except requests.RequestException as e:
        print(f"Telegram send failed: {e}")
        return False

def build_message(s: dict) -> str:
    created = s["created_at"].astimezone(IST).strftime("%d %b %Y, %I:%M %p")

    def sl(value: int) -> str:
        return str(value) if value else "N/A"  # 0 means "not set"

    return (
        f"<b>📊 Trade Signal #{s['trading_symbol']}</b>\n"
        f"<i>{html.escape(created)} IST</i>\n\n"
        f"Open: <code>{s['todays_open']}</code>\n"
        f"<b>🟢 BUY</b>\n"
        f"Entry: <code>{s['buy_trade_entry']}</code>\n"
        f"Exit: <code>{s['buy_trade_exit']}</code>\n"
        f"Ctrl: <code>{s['buy_trade_ctrl']}</code>\n"
        f"SL: <code>{sl(s['buy_stop_loss'])}</code>\n\n"
        f"<b>🔴 SELL</b>\n"
        f"Entry: <code>{s['sell_trade_entry']}</code>\n"
        f"Exit: <code>{s['sell_trade_exit']}</code>\n"
        f"Ctrl: <code>{s['sell_trade_ctrl']}</code>\n"
        f"SL: <code>{sl(s['sell_stop_loss'])}</code>"
    )

def process_alerts():
    alerts = fetch_pending_signals()
    if not alerts:
        print("No pending signals")
        return

    sent_ids = []
    for signal in alerts:
        if send_telegram_alert(build_message(signal)):
            sent_ids.append(signal["id"])

    if sent_ids:
        mark_notified(sent_ids)
    print(f"Sent {len(sent_ids)}/{len(alerts)} alert(s)")




if __name__ == "__main__":
    process_alerts()
