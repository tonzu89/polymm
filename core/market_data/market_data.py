from py_clob_client.client import ClobClient
import asyncio
import logging

logger = logging.getLogger(__name__)

class MarketData:
    def __init__(self, client: ClobClient, market_id: str):
        self.client = client
        self.market_id = market_id
        self.orderbook = None
        self.mid_price = 0.5

    async def fetch_orderbook(self):
        try:
            # Using get_order_book for detailed data
            self.orderbook = self.client.get_order_book(self.market_id)
            if self.orderbook:
                # Midpoint can also be fetched directly
                mid = self.client.get_midpoint(self.market_id)
                if mid:
                    # mid is a dict like {'mid': '0.5'}
                    if isinstance(mid, dict) and 'mid' in mid:
                        self.mid_price = float(mid['mid'])
                    else:
                        self.mid_price = float(mid)
                else:
                    # fallback to manual calculation
                    bids = self.orderbook.get('bids', [])
                    asks = self.orderbook.get('asks', [])
                    if bids and asks:
                        best_bid = float(bids[0]['price'])
                        best_ask = float(asks[0]['price'])
                        self.mid_price = (best_bid + best_ask) / 2
            return self.orderbook
        except Exception as e:
            logger.error(f"Error fetching orderbook: {e}")
            return None

    def get_mid_price(self):
        return self.mid_price
