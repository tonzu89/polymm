import logging
from decimal import Decimal, InvalidOperation
from typing import Any

from py_clob_client.client import ClobClient
from py_clob_client.clob_types import (
    AssetType,
    BalanceAllowanceParams,
    OpenOrderParams,
    OrderArgs,
    OrderType,
)
from py_clob_client.order_builder.builder import ROUNDING_CONFIG
from py_clob_client.order_builder.helpers import round_down, round_normal

logger = logging.getLogger(__name__)
TOKEN_DECIMALS = Decimal("1000000")
TERMINAL_ORDER_STATUSES = {"CANCELED", "FILLED", "EXPIRED"}


def _raw_to_units(value: Any) -> float:
    try:
        return float(Decimal(str(value or 0)) / TOKEN_DECIMALS)
    except (TypeError, ValueError, InvalidOperation):
        logger.warning("Unexpected numeric value from Polymarket API: %r", value)
        return 0.0


def _extract_allowance(response: dict) -> float:
    allowances = response.get("allowances")
    if isinstance(allowances, dict) and allowances:
        normalized_allowances = [_raw_to_units(value) for value in allowances.values()]
        return min(normalized_allowances)

    return _raw_to_units(response.get("allowance"))


def _to_decimal(value: Any) -> Decimal | None:
    try:
        return Decimal(str(value))
    except (TypeError, ValueError, InvalidOperation):
        return None


class Execution:
    def __init__(self, client: ClobClient, market_id: str):
        self.client = client
        self.market_id = market_id
        self.active_orders = []

    def cancel_all_orders(self):
        try:
            logger.info("Cancelling all active orders...")
            self.client.cancel_all()
            self.active_orders = []
            return True
        except Exception as e:
            logger.error(f"Error cancelling all orders: {e}")
            return False

    def cancel_market_orders(self):
        try:
            logger.info("Cancelling existing orders for token %s...", self.market_id)
            self.client.cancel_market_orders(asset_id=self.market_id)
            self.active_orders = []
            return True
        except Exception as e:
            logger.error(
                "Error cancelling existing orders for token %s: %s",
                self.market_id,
                e,
            )
            return False

    def _get_balance_snapshot(self, params: BalanceAllowanceParams) -> dict:
        self.client.update_balance_allowance(params)
        response = self.client.get_balance_allowance(params)
        return {
            "balance": _raw_to_units(response.get("balance")),
            "allowance": _extract_allowance(response),
        }

    def get_trading_state(self) -> dict:
        collateral = self._get_balance_snapshot(
            BalanceAllowanceParams(asset_type=AssetType.COLLATERAL)
        )
        token_inventory = self._get_balance_snapshot(
            BalanceAllowanceParams(
                asset_type=AssetType.CONDITIONAL,
                token_id=self.market_id,
            )
        )
        return {
            "collateral_balance": collateral["balance"],
            "collateral_allowance": collateral["allowance"],
            "token_balance": token_inventory["balance"],
            "token_allowance": token_inventory["allowance"],
        }

    def _get_tick_size(self) -> str:
        try:
            return str(self.client.get_tick_size(self.market_id))
        except Exception as e:
            logger.warning(
                "Could not fetch tick size for token %s, defaulting to 0.01: %s",
                self.market_id,
                e,
            )
            return "0.01"

    def _get_remaining_size(self, order: dict) -> Decimal | None:
        remaining_size = _to_decimal(order.get("size"))
        if remaining_size is not None:
            return max(remaining_size, Decimal("0"))

        original_size = _to_decimal(order.get("original_size"))
        if original_size is None:
            return None

        size_matched = _to_decimal(order.get("size_matched")) or Decimal("0")
        return max(original_size - size_matched, Decimal("0"))

    def _normalize_existing_order(self, order: dict) -> dict | None:
        side = str(order.get("side", "")).upper()
        price = _to_decimal(order.get("price"))
        size = self._get_remaining_size(order)
        if side not in {"BUY", "SELL"} or price is None or size is None:
            logger.warning("Could not normalize existing order payload: %s", order)
            return None

        return {
            "side": side,
            "price": price,
            "size": size,
            "size_matched": _to_decimal(order.get("size_matched")) or Decimal("0"),
        }

    def _normalize_target_order(self, order: dict, tick_size: str) -> dict | None:
        side = str(order.get("side", "")).upper()
        price = order.get("price")
        size = order.get("size")
        round_config = ROUNDING_CONFIG.get(tick_size)

        if side not in {"BUY", "SELL"} or price is None or size is None or round_config is None:
            logger.warning("Could not normalize target order payload: %s", order)
            return None

        try:
            normalized_price = Decimal(
                str(round_normal(float(price), round_config.price))
            )
            normalized_size = Decimal(str(round_down(float(size), round_config.size)))
        except (TypeError, ValueError):
            logger.warning("Could not normalize target order payload: %s", order)
            return None

        return {
            "side": side,
            "price": normalized_price,
            "size": normalized_size,
        }

    def _order_signature(self, order: dict) -> tuple[str, Decimal, Decimal]:
        return (order["side"], order["price"], order["size"])

    def _get_relevant_orders(self, orders: list | None = None) -> list:
        current_orders = orders if orders is not None else self.get_active_orders()
        filtered_orders = []
        for order in current_orders or []:
            status = str(order.get("status", "")).upper()
            if status in TERMINAL_ORDER_STATUSES:
                continue
            filtered_orders.append(order)
        return filtered_orders

    def get_reserved_balances(self, orders: list | None = None) -> dict:
        reserved_collateral = Decimal("0")
        reserved_tokens = Decimal("0")

        for order in self._get_relevant_orders(orders):
            normalized_order = self._normalize_existing_order(order)
            if not normalized_order:
                continue

            if normalized_order["side"] == "BUY":
                reserved_collateral += (
                    normalized_order["price"] * normalized_order["size"]
                )
            else:
                reserved_tokens += normalized_order["size"]

        return {
            "collateral": float(reserved_collateral),
            "tokens": float(reserved_tokens),
        }

    def orders_match_target(self, desired_orders: list, existing_orders: list | None = None) -> bool:
        open_orders = self._get_relevant_orders(existing_orders)
        if len(open_orders) != len(desired_orders):
            return False

        if not desired_orders:
            return True

        tick_size = self._get_tick_size()
        normalized_desired_orders = []
        normalized_existing_orders = []

        for order in desired_orders:
            normalized_order = self._normalize_target_order(order, tick_size)
            if not normalized_order:
                return False
            normalized_desired_orders.append(normalized_order)

        for order in open_orders:
            normalized_order = self._normalize_existing_order(order)
            if not normalized_order:
                return False

            if normalized_order["size_matched"] > 0:
                logger.info(
                    "Open order %s has a partial fill, refreshing quotes.",
                    order.get("id") or order.get("orderID") or "<unknown>",
                )
                return False

            normalized_existing_orders.append(normalized_order)

        desired_signatures = sorted(
            self._order_signature(order) for order in normalized_desired_orders
        )
        existing_signatures = sorted(
            self._order_signature(order) for order in normalized_existing_orders
        )
        return desired_signatures == existing_signatures

    async def place_orders(self, orders: list, existing_orders: list | None = None):
        if not orders:
            return {"success": False, "placed": 0, "kept_existing": False}

        open_orders = self._get_relevant_orders(existing_orders)
        if self.orders_match_target(orders, open_orders):
            logger.info("Existing live orders already match target quotes. Keeping them in place.")
            self.active_orders = open_orders
            return {"success": True, "placed": 0, "kept_existing": True}

        if open_orders and not self.cancel_market_orders():
            logger.warning(
                "Skipping new quotes because existing orders for token %s could not be cancelled.",
                self.market_id,
            )
            return {"success": False, "placed": 0, "kept_existing": False}

        self.active_orders = []
        placed_orders = 0

        for order in orders:
            side = order.get("side")
            price = order.get("price")
            size = order.get("size")

            if not side or price is None or size is None:
                logger.warning("Skipping malformed order payload: %s", order)
                continue

            if size <= 0:
                logger.info(
                    "Skipping %s order at %.3f because computed size is %.6f.",
                    side,
                    price,
                    size,
                )
                continue

            try:
                order_args = OrderArgs(
                    price=price,
                    size=size,
                    side=side,
                    token_id=self.market_id,
                )
                signed_order = self.client.create_order(order_args)
                resp = self.client.post_order(signed_order, OrderType.GTC)

                if isinstance(resp, dict) and not resp.get("success", True):
                    logger.error(
                        "Polymarket rejected %s %s @ %.3f: %s",
                        side,
                        size,
                        price,
                        resp,
                    )
                    continue

                logger.info(
                    "Placed order: %s %s shares @ %.3f. Response: %s",
                    side,
                    size,
                    price,
                    resp,
                )
                self.active_orders.append(resp)
                placed_orders += 1
            except Exception as e:
                logger.error("Error placing %s order @ %.3f: %s", side, price, e)

        return {
            "success": placed_orders > 0,
            "placed": placed_orders,
            "kept_existing": False,
        }

    def get_active_orders(self):
        try:
            self.active_orders = self.client.get_orders(OpenOrderParams(asset_id=self.market_id))
            return self.active_orders
        except Exception as e:
            logger.error("Error fetching active orders: %s", e)
            return self.active_orders
