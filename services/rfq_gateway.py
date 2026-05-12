"""
RFQ Gateway

Manages the FIX 4.4 protocol lifecycle for quote negotiation.
Supports both dynamic MarketMakerSimulator and CLI print output.

All FIX messages are stored in self.log for retrieval by the API layer.

FIX 4.4 Four-Step Dialogue (Section 3.3):
  Step 1: Quote Request  (35=R) -- system broadcasts to all active MMs
  Step 2: Quote          (35=S) -- MMs respond with firm prices
  Step 3: New Order Single (35=D) -- system accepts best quote(s)
  Step 4: Execution Report (35=8) -- MM confirms settlement

Two FIX engine backends:
  - Manual: pipe-delimited tag=value strings via utils.fix_utils (default)
  - QuickFIX: via QuickFIX library services.fix_engine (pass engine='quickfix')
"""
from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal

from database.models import QuoteHistory, QuoteStatus
import config

# Default imports for backward compatibility
from utils.fix_utils import (
    build_quote_request as _manual_build_quote_request,
    build_quote as _manual_build_quote,
    build_new_order_single as _manual_build_new_order_single,
    build_execution_report as _manual_build_execution_report,
    new_id as _manual_new_id,
    SIDE_SELL,
)

_FIX_ENGINE: Literal["manual", "quickfix"] = "manual"


def use_quickfix():
    """Switch FIX engine to QuickFIX. May raise ImportError if quickfix not installed."""
    global _FIX_ENGINE, build_quote_request, build_quote, build_new_order_single
    global build_execution_report, new_id
    from services.fix_engine import (
        build_quote_request, build_quote, build_new_order_single,
        build_execution_report, new_id,
    )
    _FIX_ENGINE = "quickfix"


def get_fix_engine() -> str:
    return _FIX_ENGINE


# Module-level aliases so class methods reference the current engine.
# use_quickfix() replaces these with the QuickFIX versions.
build_quote_request = _manual_build_quote_request
build_quote = _manual_build_quote
build_new_order_single = _manual_build_new_order_single
build_execution_report = _manual_build_execution_report
new_id = _manual_new_id


class RFQGateway:
    def __init__(self, session, market_makers: list,
                 simulators: dict = None, verbose: bool = True):
        """
        Args:
            session: SQLAlchemy session
            market_makers: list of MMWhitelist ORM objects
            simulators: optional dict of {mm_id: MarketMakerSimulator}
                        If None, falls back to hardcoded demo values.
            verbose: if True, print FIX messages to stdout
        """
        self.session = session
        self.market_makers = market_makers
        self.simulators = simulators or {}
        self.verbose = verbose
        self.log: list[dict] = []   # captures all FIX messages for API/frontend
        self._seq = 200

    def _next_seq(self) -> int:
        self._seq += 1
        return self._seq

    def _emit(self, direction: str, mm_id: str, msg_type: str, raw: str):
        """Store a FIX message in self.log and optionally print it."""
        entry = {
            "direction": direction,   # "SEND" or "RECV"
            "mm_id": mm_id,
            "msg_type": msg_type,
            "raw": raw,
            "ts": datetime.now(timezone.utc).strftime("%H:%M:%S"),
        }
        self.log.append(entry)
        if self.verbose:
            arrow = "->" if direction == "SEND" else "<-"
            print(f"  {arrow}{mm_id}: {raw}")

    def clear_log(self):
        self.log.clear()

    def generate_rfq_id(self) -> str:
        return f"RFQ-{new_id()}"

    # ── Step 1: Broadcast Quote Request ────────────────────────────────────

    def broadcast_quote_request(self, rfq_id: str, symbol: str,
                                 qty: Decimal, side: str = SIDE_SELL):
        """Build and 'send' FIX 35=R to all active market makers."""
        if self.verbose:
            print(f"\n  Broadcasting Quote Request to {len(self.market_makers)} Market Maker(s):")
        for mm in self.market_makers:
            msg = build_quote_request(
                rfq_id=rfq_id,
                symbol=symbol,
                qty=qty,
                side=side,
                sender_comp_id=config.FIX_SENDER_COMP_ID,
                seq_num=self._next_seq(),
            )
            msg = msg.replace("56=MM_GROUP", f"56={mm.mm_id}")
            self._emit("SEND", mm.mm_id, "35=R", msg)

    # ── Step 2: Simulate MM Responses ──────────────────────────────────────

    def simulate_mm_responses(self, rfq_id: str, symbol: str,
                               qty: Decimal) -> list[dict]:
        """
        Generate FIX 35=S Quote responses from market makers.

        Uses MarketMakerSimulator if available, otherwise falls back to
        hardcoded values matching Section 5.2 of the design document.

        Persists each quote to quote_history table.
        Returns list of parsed quote dicts for the Decision Engine.
        """
        if self.verbose:
            print(f"\n  Received Quotes (FIX 35=S):")

        rfq_context = {"symbol": symbol, "qty": qty, "side": SIDE_SELL}

        # Hardcoded fallback (reproduces design doc Section 5.2 exactly)
        _fallback = {
            "MM_ALPHA": {"bid_px": Decimal("0.8600"), "offer_px": Decimal("0.8700"),
                         "order_qty": Decimal("500"),  "seq": 601},
            "MM_BETA":  {"bid_px": Decimal("0.8500"), "offer_px": Decimal("0.8600"),
                         "order_qty": Decimal("1000"), "seq": 901},
        }

        quote_dicts = []
        for mm in self.market_makers:
            quote_id = new_id("QT-")

            # Use simulator if available, otherwise use fallback
            if mm.mm_id in self.simulators:
                sim_data = self.simulators[mm.mm_id].generate_quote(rfq_context)
                seq_num = self._next_seq()
            elif mm.mm_id in _fallback:
                sim_data = _fallback[mm.mm_id]
                seq_num = sim_data.pop("seq", self._next_seq())
            else:
                continue

            bid_px    = Decimal(str(sim_data["bid_px"]))
            offer_px  = Decimal(str(sim_data["offer_px"]))
            order_qty = Decimal(str(sim_data["order_qty"]))

            msg = build_quote(
                rfq_id=rfq_id,
                quote_id=quote_id,
                mm_id=mm.mm_id,
                sender_comp_id=config.FIX_SENDER_COMP_ID,
                bid_px=bid_px,
                offer_px=offer_px,
                qty=order_qty,
                seq_num=seq_num,
            )
            self._emit("RECV", mm.mm_id, "35=S", msg)

            record = QuoteHistory(
                quote_id=quote_id,
                rfq_id=rfq_id,
                mm_id=mm.mm_id,
                symbol=symbol,
                bid_px=float(bid_px),
                offer_px=float(offer_px),
                order_qty=float(order_qty),
                valid_until=datetime.now(timezone.utc),
                status=QuoteStatus.RECEIVED,
                received_at=datetime.now(timezone.utc),
            )
            self.session.add(record)

            quote_dicts.append({
                "quote_id": quote_id,
                "mm_id": mm.mm_id,
                "symbol": symbol,
                "bid_px": bid_px,
                "offer_px": offer_px,
                "order_qty": order_qty,
                "reliability_score": mm.reliability_score,
            })

        self.session.commit()
        return quote_dicts

    # ── Step 3: Send New Order Single ──────────────────────────────────────

    def send_new_order(self, cl_ord_id: str, mm_id: str, quote_id: str,
                        symbol: str, side: str, qty: Decimal, price: Decimal):
        """Build and 'send' FIX 35=D New Order Single."""
        msg = build_new_order_single(
            cl_ord_id=cl_ord_id,
            quote_id=quote_id,
            symbol=symbol,
            side=side,
            qty=qty,
            price=price,
            sender_comp_id=config.FIX_SENDER_COMP_ID,
            target_comp_id=mm_id,
            seq_num=self._next_seq(),
        )
        self._emit("SEND", mm_id, "35=D", msg)

        record = self.session.query(QuoteHistory).filter_by(quote_id=quote_id).first()
        if record:
            record.status = QuoteStatus.SELECTED
            self.session.commit()

    # ── Step 4: Receive Execution Report ───────────────────────────────────

    def receive_execution_report(self, cl_ord_id: str, mm_id: str,
                                  fill_qty: Decimal, fill_px: Decimal,
                                  seq_num: int = None) -> dict:
        """Simulate receiving FIX 35=8 Execution Report from MM."""
        order_id = new_id("EXEC-")
        msg = build_execution_report(
            cl_ord_id=cl_ord_id,
            order_id=order_id,
            mm_id=mm_id,
            sender_comp_id=config.FIX_SENDER_COMP_ID,
            fill_qty=fill_qty,
            fill_px=fill_px,
            seq_num=seq_num or self._next_seq(),
        )
        self._emit("RECV", mm_id, "35=8", msg)
        return {"order_id": order_id, "cl_ord_id": cl_ord_id,
                "mm_id": mm_id, "fill_qty": fill_qty, "fill_px": fill_px}
