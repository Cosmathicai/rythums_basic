from trader_hunter_v1 import get_sma_base

TOKEN = "your_access_token"
KEY = "NSE_INDEX|Nifty 50"

base = get_sma_base(KEY, TOKEN, unit="minutes", interval=15)
print(base)                       # sums for 20, 26, 200, 224
#print(live_sma(base, 20, 100.0))  # SMA20 if the price were 100