import asyncio
import logging
from config import settings
from core.connector.polymarket import PolymarketConnector
from core.market_data.market_data import MarketData
from core.trading_engine.engine import TradingEngine
from core.execution.execution import Execution
from tg_bot.bot import start_tg_bot, send_alert, set_engine_reference

# Setup logging to both file and console
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("bot.log"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

async def main():
    logger.info("Starting Polymarket Market Maker Bot...")
    
    # Initialize connector
    connector = PolymarketConnector()
    client = connector.client
    
    # Direct EOA wallets need on-chain approvals before trading.
    # This may send Polygon transactions the first time the wallet is used.
    if settings.SIGNATURE_TYPE == 0:
        logger.info("New MetaMask/EOA wallet detected. Ensuring token allowances...")
        connector.update_allowances()
    
    # Initialize modules
    market_id = settings.MARKET_ID
    if not market_id:
        logger.error("MARKET_ID is not set in .env. Exiting.")
        return

    market_data = MarketData(client, market_id)
    execution = Execution(client, market_id)
    engine = TradingEngine(market_data, execution)
    
    # Provide engine reference to TG bot for reports
    set_engine_reference(engine)
    
    # Start Telegram bot
    asyncio.create_task(start_tg_bot())
    await asyncio.sleep(1) # wait for bot to start
    await send_alert("Bot successfully started and connected to Polymarket.")

    # Main trading loop
    try:
        while True:
            if settings.is_running:
                await engine.run_cycle()
            else:
                # Idle when stopped
                pass
            await asyncio.sleep(5) # loop interval
            
    except Exception as e:
        logger.error(f"Critical error in main loop: {e}")
        await send_alert(f"Critical error: {e}")
        settings.is_running = False
        execution.cancel_all_orders()

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Bot stopped manually.")
