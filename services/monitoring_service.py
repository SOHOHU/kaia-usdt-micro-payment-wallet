"""
Monitoring Service

Continuously polls pool balances and triggers rebalancing events.
Operates on a polling cycle (simulated as a single check in demo).

Two trigger conditions (Section 3.1):
  1. Inventory Imbalance: |current_weight - target_weight| / target_weight > threshold (±20%)
  2. Price Advantage:     oracle_price > WAC * (1 + advantage_threshold) (>0.5%)
"""
from decimal import Decimal


class MonitoringService:
    def __init__(self, session, oracle_prices: dict, target_weights: dict,
                 pool_state: dict, wac_state: dict,
                 deviation_threshold: Decimal, price_advantage_threshold: Decimal):
        """
        Args:
            session: SQLAlchemy session
            oracle_prices: {asset: Decimal USD price}
            target_weights: {asset: Decimal target weight, e.g. 0.50}
            pool_state: mutable {asset: Decimal units} — updated after trades
            wac_state: {asset: Decimal WAC in USD} — read for price advantage check
            deviation_threshold: e.g. Decimal("0.20") for ±20%
            price_advantage_threshold: e.g. Decimal("0.005") for 0.5%
        """
        self.session = session
        self.oracle_prices = oracle_prices
        self.target_weights = target_weights
        self.pool_state = pool_state
        self.wac_state = wac_state
        self.deviation_threshold = deviation_threshold
        self.price_advantage_threshold = price_advantage_threshold

    def get_pool_usd_values(self) -> dict:
        """Convert each asset's balance to USD using oracle prices."""
        return {
            asset: qty * self.oracle_prices[asset]
            for asset, qty in self.pool_state.items()
        }

    def get_total_usd(self) -> Decimal:
        return sum(self.get_pool_usd_values().values())

    def get_current_weights(self) -> dict:
        """Calculate actual portfolio weights (USD value / total USD)."""
        usd_values = self.get_pool_usd_values()
        total = sum(usd_values.values())
        if total == Decimal("0"):
            return {asset: Decimal("0") for asset in self.pool_state}
        return {asset: usd / total for asset, usd in usd_values.items()}

    def check_deviation(self) -> dict:
        """
        Calculate relative deviation from target weight for each asset.

        deviation = (current_weight - target_weight) / target_weight
        Positive = overweight, Negative = underweight
        """
        current = self.get_current_weights()
        return {
            asset: (current[asset] - self.target_weights[asset]) / self.target_weights[asset]
            for asset in self.pool_state
        }

    def check_price_advantage(self) -> bool:
        """
        Return True if any asset's oracle price is better than its WAC
        by more than the price advantage threshold.
        """
        for asset in self.pool_state:
            oracle = self.oracle_prices.get(asset, Decimal("0"))
            wac = self.wac_state.get(asset, Decimal("0"))
            if wac > Decimal("0"):
                advantage = (oracle - wac) / wac
                if advantage > self.price_advantage_threshold:
                    return True
        return False

    def should_rebalance(self) -> tuple[bool, str]:
        """
        Check if a rebalancing event should be triggered.

        Returns (True, reason) or (False, "").
        """
        deviations = self.check_deviation()
        for asset, dev in deviations.items():
            if abs(dev) > self.deviation_threshold:
                return True, "DEVIATION"

        if self.check_price_advantage():
            return True, "PRICE_ADVANTAGE"

        return False, ""

    def compute_rebalance_order(self) -> dict:
        """
        Calculate which asset to sell, which to buy, and how much.

        Strategy: sell the most overweight asset to restore target weights.
        Returns: {sell_asset, buy_asset, sell_qty (units of sell_asset)}
        """
        deviations = self.check_deviation()
        usd_values = self.get_pool_usd_values()
        total_usd = self.get_total_usd()

        # Find most overweight asset (highest positive deviation)
        sell_asset = max(deviations, key=lambda a: deviations[a])
        # Buy the most underweight asset
        buy_asset = min(deviations, key=lambda a: deviations[a])

        # Target USD value for the sell asset
        target_usd = total_usd * self.target_weights[sell_asset]
        current_usd = usd_values[sell_asset]
        excess_usd = current_usd - target_usd

        # Convert excess USD value to units of the sell asset
        sell_qty = excess_usd / self.oracle_prices[sell_asset]

        return {
            "sell_asset": sell_asset,
            "buy_asset": buy_asset,
            "sell_qty": sell_qty.quantize(Decimal("1")),  # round to whole units
        }

    def apply_trade(self, sell_asset: str, sell_qty: Decimal,
                    buy_asset: str, buy_qty: Decimal):
        """Update pool balances after a completed trade."""
        self.pool_state[sell_asset] -= sell_qty
        self.pool_state[buy_asset] += buy_qty

    def print_pool_state(self, label: str = "POOL STATE"):
        """Print current pool state with weights and USD values."""
        usd_values = self.get_pool_usd_values()
        total_usd = self.get_total_usd()
        weights = self.get_current_weights()

        print(f"\n  {'-' * 70}")
        print(f"  {label}")
        print(f"  {'-' * 70}")
        print(f"  {'Asset':<12} {'Units':>12} {'Oracle Price':>14} {'USD Value':>12} {'Weight':>10}  {'Target':>8}")
        print(f"  {'-' * 70}")
        for asset in self.pool_state:
            wac = self.wac_state.get(asset, Decimal("0"))
            print(f"  {asset:<12} {float(self.pool_state[asset]):>12,.2f} "
                  f"${float(self.oracle_prices[asset]):>12.4f}  "
                  f"${float(usd_values[asset]):>10,.2f}  "
                  f"{float(weights[asset]) * 100:>8.2f}%  "
                  f"{float(self.target_weights[asset]) * 100:>7.1f}%  "
                  f"  WAC=${float(wac):.4f}")
        print(f"  {'-' * 70}")
        print(f"  {'TOTAL USD':>40}  ${float(total_usd):>10,.2f}")
