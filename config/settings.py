import os
from dotenv import load_dotenv

load_dotenv()

# Polymarket API Credentials
POLYMARKET_KEY = os.getenv("POLYMARKET_KEY")
POLYMARKET_SECRET = os.getenv("POLYMARKET_SECRET")
POLYMARKET_PASSPHRASE = os.getenv("POLYMARKET_PASSPHRASE")
PRIVATE_KEY = os.getenv("PRIVATE_KEY")
FUNDER_ADDRESS = os.getenv("FUNDER_ADDRESS")
SIGNATURE_TYPE = int(os.getenv("SIGNATURE_TYPE", "1"))

# RPC Node
RPC_URL = os.getenv("RPC_URL")

# Telegram Bot
TG_BOT_TOKEN = os.getenv("TG_BOT_TOKEN")
TG_OWNER_ID = int(os.getenv("TG_OWNER_ID", "0"))

# Trading Configuration
MARKET_ID = os.getenv("MARKET_ID")
DAILY_STOP_LOSS = float(os.getenv("DAILY_STOP_LOSS", "50.0"))
BASE_SPREAD_CENTS = float(os.getenv("BASE_SPREAD_CENTS", "2.0"))
REPORT_INTERVAL_HOURS = float(os.getenv("REPORT_INTERVAL_HOURS", "1.0"))
ORDER_SIZE_SHARES = float(os.getenv("ORDER_SIZE_SHARES", "5.0"))

# State defaults
is_running = True
current_spread = BASE_SPREAD_CENTS
