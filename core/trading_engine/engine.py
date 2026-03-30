import logging
from config import settings

logger = logging.getLogger(__name__)

class TradingEngine:
    def __init__(self, market_data, execution, daily_stop_loss=None):
        self.market_data = market_data
        self.execution = execution
        self.daily_stop_loss = daily_stop_loss or settings.DAILY_STOP_LOSS
        self.current_loss = 0.0
        
        # Risk management state
        self.inventory = {"yes": 0, "no": 0}
        
        # Stats for reporting
        self.stats = {
            "orders_placed": 0,
            "orders_filled": 0,
            "pnl": 0.0
        }

    def reset_stats(self):
        stats_copy = self.stats.copy()
        self.stats = {
            "orders_placed": 0,
            "orders_filled": 0,
            "pnl": self.stats["pnl"] # keep overall PnL or reset? Usually keep cumulative for session, but let's reset interval stats
        }
        # To just reset the interval stats but keep PnL tracking accurate, we can separate them
        # Let's just return the copy for the report
        return stats_copy

    def check_kill_switch(self):
        if self.current_loss >= self.daily_stop_loss:
            logger.critical("KILL SWITCH TRIGGERED: Daily stop loss exceeded.")
            settings.is_running = False
            self.execution.cancel_all_orders()
            return True
        return False

    def _get_min_order_size(self) -> float:
        orderbook = self.market_data.orderbook
        if not orderbook:
            return 0.0

        raw_value = None
        if hasattr(orderbook, "min_order_size"):
            raw_value = orderbook.min_order_size
        elif isinstance(orderbook, dict):
            raw_value = orderbook.get("min_order_size")

        try:
            return float(raw_value or 0)
        except (TypeError, ValueError):
            return 0.0

    async def calculate_orders(self):
        # 1. Check if running
        if not settings.is_running:
            return

        # 2. Check Risk
        if self.check_kill_switch():
            return

        existing_orders = self.execution.get_active_orders()
        reserved_balances = self.execution.get_reserved_balances(existing_orders)

        mid_price = self.market_data.get_mid_price()
        spread_price = settings.current_spread / 100.0  # convert cents to fraction

        bid_price = max(0.01, mid_price - (spread_price / 2))
        ask_price = min(0.99, mid_price + (spread_price / 2))

        trading_state = self.execution.get_trading_state()
        collateral_balance = (
            trading_state["collateral_balance"] + reserved_balances["collateral"]
        )
        collateral_allowance = (
            trading_state["collateral_allowance"] + reserved_balances["collateral"]
        )
        token_inventory = trading_state["token_balance"] + reserved_balances["tokens"]
        self.inventory["yes"] = token_inventory
        self.inventory["no"] = 0.0

        if reserved_balances["collateral"] > 0 or reserved_balances["tokens"] > 0:
            logger.info(
                "Open orders currently reserve: USDC %.4f, token %.4f",
                reserved_balances["collateral"],
                reserved_balances["tokens"],
            )

        logger.info(
            "Available balances: USDC %.4f, token %.4f",
            trading_state["collateral_balance"],
            trading_state["token_balance"],
        )

        # Adjust for inventory skew
        if self.inventory["yes"] > 100:
            bid_price -= 0.01
            ask_price -= 0.01
        elif self.inventory["no"] > 100:
            bid_price += 0.01
            ask_price += 0.01

        logger.info(f"Calculated target prices: Bid {bid_price:.3f}, Ask {ask_price:.3f}")

        orders_to_place = []
        min_order_size = self._get_min_order_size()

        max_affordable_buy = (
            collateral_balance / bid_price if bid_price > 0 else 0.0
        )
        buy_size = min(settings.ORDER_SIZE_SHARES, max_affordable_buy)
        sell_size = min(settings.ORDER_SIZE_SHARES, token_inventory)

        if (
            collateral_allowance > 0
            and buy_size > 0
            and buy_size >= min_order_size
        ):
            orders_to_place.append({"side": "BUY", "price": bid_price, "size": buy_size})
        else:
            if settings.ORDER_SIZE_SHARES < min_order_size:
                logger.info(
                    "Skipping BUY order: configured ORDER_SIZE_SHARES %.4f is below market min size %.4f.",
                    settings.ORDER_SIZE_SHARES,
                    min_order_size,
                )
            else:
                logger.info(
                    "Skipping BUY order: effective USDC %.4f, effective allowance %.4f, min size %.4f.",
                    collateral_balance,
                    collateral_allowance,
                    min_order_size,
                )

        if sell_size > 0 and sell_size >= min_order_size:
            orders_to_place.append({"side": "SELL", "price": ask_price, "size": sell_size})
        else:
            if settings.ORDER_SIZE_SHARES < min_order_size and token_inventory > 0:
                logger.info(
                    "Skipping SELL order: configured ORDER_SIZE_SHARES %.4f is below market min size %.4f.",
                    settings.ORDER_SIZE_SHARES,
                    min_order_size,
                )
            else:
                logger.info(
                    "Skipping SELL order: token inventory %.4f, min size %.4f.",
                    token_inventory,
                    min_order_size,
                )

        if orders_to_place:
            result = await self.execution.place_orders(
                orders_to_place,
                existing_orders=existing_orders,
            )
            if result["placed"] > 0:
                self.stats["orders_placed"] += result["placed"]
        else:
            if existing_orders:
                logger.info(
                    "No target orders for this cycle. Cancelling %s existing open order(s).",
                    len(existing_orders),
                )
                if not self.execution.cancel_market_orders():
                    logger.warning(
                        "Could not cancel existing orders after strategy produced no target quotes."
                    )
            else:
                logger.info("No orders to place for this cycle.")

    async def run_cycle(self):
        orderbook = await self.market_data.fetch_orderbook()
        
        # Если стакан не найден (например, неверный ID), пропускаем цикл
        if not orderbook:
            logger.warning(f"Orderbook not found for market {settings.MARKET_ID}. Skipping cycle.")
            return
            
        await self.calculate_orders()
