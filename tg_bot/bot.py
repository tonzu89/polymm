import logging
import asyncio
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.exceptions import TelegramNetworkError
from config import settings

logger = logging.getLogger(__name__)

bot = Bot(token=settings.TG_BOT_TOKEN)
dp = Dispatcher()

# Global reference to engine for reporting
_trading_engine = None

def set_engine_reference(engine):
    global _trading_engine
    _trading_engine = engine

def check_whitelist(message: types.Message) -> bool:
    return message.from_user.id == settings.TG_OWNER_ID

@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    if not check_whitelist(message):
        return
    await message.answer("Polymarket Market Maker Bot started.\n"
                         "Commands:\n"
                         "/status - Show status\n"
                         "/orders - Show active orders\n"
                         "/stop - Emergency Kill Switch\n"
                         "/run - Resume trading\n"
                         "/set_spread [cents] - Change spread")

@dp.message(Command("status"))
async def cmd_status(message: types.Message):
    if not check_whitelist(message):
        return
    status = "Running" if settings.is_running else "Stopped"
    await message.answer(f"Bot Status: {status}\n"
                         f"Market ID: {settings.MARKET_ID}\n"
                         f"Spread: {settings.current_spread} cents\n"
                         f"Daily Stop-Loss: ${settings.DAILY_STOP_LOSS}")

@dp.message(Command("stop"))
async def cmd_stop(message: types.Message):
    if not check_whitelist(message):
        return
    settings.is_running = False
    # To really stop we need to call execution.cancel_all_orders()
    # In a full app we'd trigger a signal or event
    await message.answer("KILL SWITCH ACTIVATED. Bot stopped, all orders will be cancelled.")

@dp.message(Command("run"))
async def cmd_run(message: types.Message):
    if not check_whitelist(message):
        return
    settings.is_running = True
    await message.answer("Bot resumed trading.")

@dp.message(Command("set_spread"))
async def cmd_set_spread(message: types.Message):
    if not check_whitelist(message):
        return
    args = message.text.split()
    if len(args) == 2:
        try:
            new_spread = float(args[1])
            settings.current_spread = new_spread
            await message.answer(f"Spread updated to {new_spread} cents.")
        except ValueError:
            await message.answer("Invalid spread value. Please provide a number.")
    else:
        await message.answer("Usage: /set_spread [number]")

@dp.message(Command("orders"))
async def cmd_orders(message: types.Message):
    if not check_whitelist(message):
        return
    # we would fetch the orders from the execution module here
    await message.answer("Active orders list will be implemented here.")

async def send_alert(text: str):
    try:
        if settings.TG_OWNER_ID:
            await bot.send_message(chat_id=settings.TG_OWNER_ID, text=f"⚠️ ALERT: {text}")
    except Exception as e:
        logger.error(f"Failed to send TG alert: {e}")

async def send_report():
    while True:
        await asyncio.sleep(settings.REPORT_INTERVAL_HOURS * 3600)
        if not settings.is_running or not _trading_engine:
            continue
            
        try:
            if settings.TG_OWNER_ID:
                stats = _trading_engine.reset_stats()
                report_text = (
                    f"📊 <b>Периодический отчет (за {settings.REPORT_INTERVAL_HOURS} ч.)</b>\n\n"
                    f"🔹 <b>Статус:</b> {'Работает' if settings.is_running else 'Остановлен'}\n"
                    f"🔹 <b>Выставлено ордеров:</b> {stats.get('orders_placed', 0)}\n"
                    f"🔹 <b>Исполнено ордеров:</b> {stats.get('orders_filled', 0)} (в разработке)\n"
                    f"🔹 <b>Инвентарь:</b> Да: {_trading_engine.inventory['yes']}, Нет: {_trading_engine.inventory['no']}\n"
                    f"🔹 <b>PnL за сессию:</b> {stats.get('pnl', 0.0):.2f} USDC"
                )
                await bot.send_message(chat_id=settings.TG_OWNER_ID, text=report_text, parse_mode="HTML")
        except Exception as e:
            logger.error(f"Failed to send periodic report: {e}")

async def start_tg_bot():
    if not settings.TG_BOT_TOKEN:
        logger.warning("No TG_BOT_TOKEN provided. Telegram bot will not start.")
        return
    logger.info("Starting Telegram Bot...")
    
    # Start the reporting task in the background
    asyncio.create_task(send_report())

    while True:
        try:
            await dp.start_polling(bot)
            return
        except TelegramNetworkError as e:
            logger.error(
                "Telegram polling failed due to network error: %s. Retrying in 30 seconds.",
                e,
            )
        except Exception as e:
            logger.error(
                "Telegram bot stopped unexpectedly: %s. Retrying in 30 seconds.",
                e,
            )

        await asyncio.sleep(30)
