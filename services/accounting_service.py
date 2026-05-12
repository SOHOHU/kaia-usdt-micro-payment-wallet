"""
Accounting Service

Tracks Profit & Loss with per-trading-pair granularity.
Implements Mark-to-Market principle:
  - Realized P&L on the disposal (sell) side
  - Cost basis reset on the acquisition (buy) side at Fair Market Value

P&L Formula (bid price is in TOKEN_B per TOKEN_C, not USD directly):
  realized_pnl = (fill_px_ratio * oracle_price_buy_asset - wac_sell_asset) * fill_qty

Example (from design doc Section 5.3):
  MM_Alpha: (0.86 * 1.50 - 1.20) * 500 = (1.29 - 1.20) * 500 = +$45.00
  MM_Beta:  (0.85 * 1.50 - 1.20) * 500 = (1.275 - 1.20) * 500 = +$37.50
"""
from decimal import Decimal
from database.models import TradeLedger


class AccountingService:
    def __init__(self, session, wac_state: dict):
        """
        Args:
            session: SQLAlchemy session
            wac_state: mutable dict of {asset: Decimal WAC in USD}
                       e.g. {"TOKEN_C": Decimal("1.20"), "TOKEN_B": Decimal("1.50")}
        """
        self.session = session
        self.wac_state = wac_state

    def compute_pnl_for_fill(self, fill_px: Decimal, oracle_price_buy: Decimal,
                              wac_sell: Decimal, fill_qty: Decimal) -> Decimal:
        """
        Calculate realized P&L for one fill on the disposal (sell) side.

        Args:
            fill_px: Exchange rate (units of buy_asset per unit of sell_asset)
            oracle_price_buy: USD price of the buy asset (oracle)
            wac_sell: Weighted Average Cost of the sell asset (USD)
            fill_qty: Units of sell asset disposed

        Returns:
            Realized P&L in USD
        """
        usd_received_per_unit = fill_px * oracle_price_buy
        pnl = (usd_received_per_unit - wac_sell) * fill_qty
        return pnl

    def record_trade(self, cl_ord_id: str, pair_id: str, direction: str,
                     exec_price: Decimal, exec_volume: Decimal,
                     pnl: Decimal, settlement_ref: str = None):
        """Persist a completed fill to the trade_ledger table."""
        entry = TradeLedger(
            cl_ord_id=cl_ord_id,
            pair_id=pair_id,
            direction=direction,
            exec_price=float(exec_price),
            exec_volume=float(exec_volume),
            cost_basis_prev=float(self.wac_state.get(pair_id.split("/")[0], Decimal("0"))),
            realized_pnl=float(pnl),
            settlement_ref=settlement_ref,
        )
        self.session.add(entry)
        self.session.commit()

    def update_wac(self, asset: str, prev_qty: Decimal, prev_wac: Decimal,
                   added_qty: Decimal, purchase_price: Decimal) -> Decimal:
        """
        Update Weighted Average Cost using the WAC formula.

        new_wac = (prev_qty * prev_wac + added_qty * purchase_price) / (prev_qty + added_qty)

        The purchase_price is the Fair Market Value (oracle price) at time of trade,
        NOT the exchange rate — this prevents double-counting of profit.

        Returns the new WAC and updates wac_state in-place.
        """
        total_value = prev_qty * prev_wac + added_qty * purchase_price
        total_qty = prev_qty + added_qty
        new_wac = total_value / total_qty
        self.wac_state[asset] = new_wac
        return new_wac

    def get_ledger_summary(self):
        """Print all trade_ledger rows in a formatted table."""
        entries = self.session.query(TradeLedger).all()
        sep = "  +" + "-"*10 + "+" + "-"*14 + "+" + "-"*11 + "+" + "-"*12 + "+" + "-"*11 + "+" + "-"*15 + "+" + "-"*14 + "+"
        print()
        print(sep)
        print("  | entry_id | cl_ord_id    | direction | exec_price |  volume   | cost_basis    | realized_pnl |")
        print(sep)
        total_pnl = Decimal("0")
        for e in entries:
            pnl = Decimal(str(e.realized_pnl))
            total_pnl += pnl
            print(f"  | {e.entry_id:<8} | {e.cl_ord_id:<12} | {e.direction:<9} | {float(e.exec_price):<10.4f} | "
                  f"{float(e.exec_volume):<9.2f} | {float(e.cost_basis_prev):<13.4f} | "
                  f"${float(e.realized_pnl):<11.2f} |")
        print(sep)
        print(f"  Total Realized P&L: ${total_pnl:.2f} USD")
        return total_pnl
