"""
Market Maker Simulator

Dynamically generates FIX 35=S Quote responses based on oracle prices.
Each MM has different behavioral parameters (spread, fill capacity)
to simulate realistic market competition.

How bid price is derived:
  base_rate = oracle_price[sell_asset] / oracle_price[buy_asset]
  bid_px    = base_rate * (1 - spread)   <- MM buys at a discount

Example with TOKEN_C oracle=$1.00, TOKEN_B oracle=$1.50:
  base_rate = 1.00 / 1.50 = 0.6667 TOKEN_B per TOKEN_C
  MM_ALPHA spread 2%: bid = 0.6667 * 0.98 = 0.6533
  (Design doc uses pre-set prices 0.86/0.85, which implies a different oracle ratio)
"""
import random
from decimal import Decimal, ROUND_HALF_UP


class MarketMakerSimulator:
    def __init__(self, mm_id: str, spread_min: float, spread_max: float,
                 fill_ratio_min: float, fill_ratio_max: float,
                 oracle_prices: dict, seed: int = None):
        """
        Args:
            mm_id: Identifier matching MMWhitelist
            spread_min/max: Range of spread applied to base rate (e.g. 0.01 = 1%)
            fill_ratio_min/max: Fraction of requested qty this MM will offer (e.g. 0.5 = 50%)
            oracle_prices: {asset: Decimal USD price}
            seed: Optional random seed for reproducibility
        """
        self.mm_id = mm_id
        self.spread_min = spread_min
        self.spread_max = spread_max
        self.fill_ratio_min = fill_ratio_min
        self.fill_ratio_max = fill_ratio_max
        self.oracle_prices = oracle_prices
        self._rng = random.Random(seed)

    def generate_quote(self, rfq: dict) -> dict:
        """
        Generate a quote in response to an RFQ.

        Args:
            rfq: dict with keys: symbol, qty (Decimal), side

        Returns:
            dict: {mm_id, bid_px, offer_px, order_qty}
        """
        symbol: str = rfq["symbol"]           # e.g. "TOKEN_C/TOKEN_B"
        requested_qty: Decimal = rfq["qty"]
        side: str = rfq.get("side", "2")      # "2" = Sell (system selling)

        sell_asset, buy_asset = symbol.split("/")

        oracle_sell = self.oracle_prices.get(sell_asset)
        oracle_buy  = self.oracle_prices.get(buy_asset)

        if oracle_sell is None or oracle_buy is None:
            raise ValueError(f"Oracle price missing for {sell_asset} or {buy_asset}")

        # Base exchange rate: units of buy_asset per unit of sell_asset
        base_rate = oracle_sell / oracle_buy

        # Apply random spread: MM bids below base rate (buying the sell_asset cheap)
        spread = Decimal(str(self._rng.uniform(self.spread_min, self.spread_max)))
        bid_px = (base_rate * (Decimal("1") - spread)).quantize(
            Decimal("0.0001"), rounding=ROUND_HALF_UP
        )

        # Offer price is slightly above base rate (MM sells the sell_asset at premium)
        offer_px = (base_rate * (Decimal("1") + spread * Decimal("0.5"))).quantize(
            Decimal("0.0001"), rounding=ROUND_HALF_UP
        )

        # Random fill ratio determines how much of the requested qty this MM can fill
        fill_ratio = Decimal(str(self._rng.uniform(self.fill_ratio_min, self.fill_ratio_max)))
        order_qty = (requested_qty * fill_ratio).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
        # Ensure at least 1 unit
        order_qty = max(order_qty, Decimal("1"))

        return {
            "mm_id": self.mm_id,
            "bid_px": bid_px,
            "offer_px": offer_px,
            "order_qty": order_qty,
        }


def create_default_simulators(oracle_prices: dict, seed: int = None) -> dict:
    """
    Create simulator instances for MM_ALPHA and MM_BETA with default parameters.

    MM_ALPHA: tighter spread (better price) but only fills 40-60% of qty
    MM_BETA:  wider spread  (worse price)  but fills 80-100% of qty
    """
    return {
        "MM_ALPHA": MarketMakerSimulator(
            mm_id="MM_ALPHA",
            spread_min=0.01,         # 1% min spread
            spread_max=0.03,         # 3% max spread
            fill_ratio_min=0.40,     # fills 40-60% of requested qty
            fill_ratio_max=0.60,
            oracle_prices=oracle_prices,
            seed=seed,
        ),
        "MM_BETA": MarketMakerSimulator(
            mm_id="MM_BETA",
            spread_min=0.03,         # 3% min spread
            spread_max=0.06,         # 6% max spread
            fill_ratio_min=0.80,     # fills 80-100% of requested qty
            fill_ratio_max=1.00,
            oracle_prices=oracle_prices,
            seed=(seed + 1) if seed is not None else None,
        ),
    }
