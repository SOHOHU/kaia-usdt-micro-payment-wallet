"""
Decision Engine

Ranks incoming quotes using a 3-tier priority hierarchy and applies
a "Waterfall" execution strategy to fill the required quantity.

Quote Ranking (Section 3.2):
  Tier 1 (Primary):   bid_px DESC  — best price first
  Tier 2 (Secondary): order_qty DESC — larger fill reduces fragmentation
  Tier 3 (Tertiary):  reliability_score DESC — tiebreaker

Waterfall Execution:
  Stage 1 - Fill-or-Kill (FoK): single MM covers full qty at best price
  Stage 2 - Multi-Fill: aggregate from top-ranked quotes until filled
  Stage 3 - Partial Fill: execute maximum available, log residual warning
"""
from decimal import Decimal


class DecisionEngine:
    def __init__(self, session):
        self.session = session

    def rank_quotes(self, quotes: list[dict]) -> list[dict]:
        """
        Sort quotes by 3-tier priority.

        Each quote dict must have keys: bid_px, order_qty, reliability_score
        Returns sorted list (best first).
        """
        return sorted(
            quotes,
            key=lambda q: (
                Decimal(str(q["bid_px"])),          # Tier 1: price DESC
                Decimal(str(q["order_qty"])),        # Tier 2: qty DESC
                int(q["reliability_score"]),         # Tier 3: reliability DESC
            ),
            reverse=True,
        )

    def waterfall_execute(self, ranked_quotes: list[dict],
                          required_qty: Decimal) -> list[dict]:
        """
        Apply Waterfall execution strategy.

        Returns a list of fill dicts:
          [{"mm_id", "fill_qty", "fill_px", "quote_id", "fill_type"}]

        fill_type is one of: "FoK", "Multi-Fill", "Partial"
        """
        fills = []

        # ── Stage 1: Fill-or-Kill ──────────────────────────────────────────
        # Check if the top-ranked (best price) MM can fill the entire order.
        print("\n  [Stage 1 - Fill-or-Kill check]")
        best = ranked_quotes[0]
        best_qty = Decimal(str(best["order_qty"]))
        if best_qty >= required_qty:
            print(f"    FoK SUCCESS: {best['mm_id']} can fill {required_qty} @ {best['bid_px']}")
            fills.append({
                "mm_id": best["mm_id"],
                "fill_qty": required_qty,
                "fill_px": Decimal(str(best["bid_px"])),
                "quote_id": best["quote_id"],
                "fill_type": "FoK",
            })
            return fills

        print(f"    FoK FAILED: best quote ({best['mm_id']}) only has {best_qty} units, need {required_qty}")

        # ── Stage 2: Multi-Fill (Liquidity Aggregation) ────────────────────
        print("\n  [Stage 2 - Multi-Fill aggregation]")
        remaining = required_qty
        candidate_fills = []

        for quote in ranked_quotes:
            if remaining <= Decimal("0"):
                break
            available = Decimal(str(quote["order_qty"]))
            take = min(available, remaining)
            candidate_fills.append({
                "mm_id": quote["mm_id"],
                "fill_qty": take,
                "fill_px": Decimal(str(quote["bid_px"])),
                "quote_id": quote["quote_id"],
                "fill_type": "Multi-Fill",
            })
            remaining -= take
            print(f"    Taking {take} from {quote['mm_id']} @ {quote['bid_px']}  (remaining: {remaining})")

        if remaining <= Decimal("0"):
            print(f"    Multi-Fill SUCCESS: fully covered {required_qty} units")
            return candidate_fills

        # ── Stage 3: Partial Fill ──────────────────────────────────────────
        print(f"\n  [Stage 3 - Partial Fill fallback]")
        total_available = required_qty - remaining
        print(f"    WARNING: Insufficient liquidity. Executing {total_available}/{required_qty} units.")
        print(f"    Residual {remaining} units scheduled for next RFQ round.")
        for f in candidate_fills:
            f["fill_type"] = "Partial"
        return candidate_fills

    def calculate_weighted_avg_price(self, fills: list[dict]) -> Decimal:
        """Calculate volume-weighted average execution price across all fills."""
        total_value = sum(f["fill_qty"] * f["fill_px"] for f in fills)
        total_qty = sum(f["fill_qty"] for f in fills)
        if total_qty == Decimal("0"):
            return Decimal("0")
        return total_value / total_qty
