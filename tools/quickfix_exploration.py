"""
QuickFIX Exploration PoC — Side-by-side comparison with current manual implementation.

This script demonstrates that QuickFIX can construct the same FIX 4.4 messages
our system uses (35=R, 35=S, 35=D, 35=8), and highlights the key differences.

Run: source .venv/bin/activate && python3 tools/quickfix_exploration.py
"""
import sys
sys.path.insert(0, ".")

import quickfix as fix
from decimal import Decimal

from utils.fix_utils import (
    build_quote_request, build_quote, build_new_order_single, build_execution_report
)

# ── FIX DataDictionary for field validation ────────────────────────────
# QuickFIX comes with a FIX44.xml. We'll create minimal session settings for
# message construction (no networking needed for this PoC).
import quickfix44


def qf_build_quote_request(rfq_id, symbol, qty, side, sender, target):
    """QuickFIX version of build_quote_request (35=R)."""
    msg = fix.Message()
    header = msg.getHeader()
    header.setField(fix.BeginString("FIX.4.4"))
    header.setField(fix.MsgType("R"))
    header.setField(fix.SenderCompID(sender))
    header.setField(fix.TargetCompID(target))
    msg.setField(fix.Symbol(symbol))
    msg.setField(fix.Side(side))
    msg.setField(fix.OrderQty(float(qty)))
    msg.setField(fix.QuoteReqID(rfq_id))
    return msg


def qf_build_quote(rfq_id, quote_id, mm_id, sender, bid_px, offer_px, qty):
    """QuickFIX version of build_quote (35=S)."""
    msg = fix.Message()
    header = msg.getHeader()
    header.setField(fix.BeginString("FIX.4.4"))
    header.setField(fix.MsgType("S"))
    header.setField(fix.SenderCompID(mm_id))
    header.setField(fix.TargetCompID(sender))
    msg.setField(fix.OrderQty(float(qty)))
    msg.setField(fix.QuoteID(quote_id))
    msg.setField(fix.QuoteReqID(rfq_id))
    msg.setField(fix.BidPx(float(bid_px)))
    msg.setField(fix.OfferPx(float(offer_px)))
    return msg


def qf_build_new_order(cl_ord_id, quote_id, symbol, side, qty, price, sender, target):
    """QuickFIX version of build_new_order_single (35=D)."""
    msg = fix.Message()
    header = msg.getHeader()
    header.setField(fix.BeginString("FIX.4.4"))
    header.setField(fix.MsgType("D"))
    header.setField(fix.SenderCompID(sender))
    header.setField(fix.TargetCompID(target))
    msg.setField(fix.ClOrdID(cl_ord_id))
    msg.setField(fix.OrderQty(float(qty)))
    msg.setField(fix.OrdType("D"))  # Previously Quoted
    msg.setField(fix.Price(float(price)))
    msg.setField(fix.Side(side))
    msg.setField(fix.Symbol(symbol))
    msg.setField(fix.QuoteID(quote_id))
    return msg


def qf_build_exec_report(cl_ord_id, order_id, mm_id, sender, fill_qty, fill_px):
    """QuickFIX version of build_execution_report (35=8)."""
    msg = fix.Message()
    header = msg.getHeader()
    header.setField(fix.BeginString("FIX.4.4"))
    header.setField(fix.MsgType("8"))
    header.setField(fix.SenderCompID(mm_id))
    header.setField(fix.TargetCompID(sender))
    msg.setField(fix.ClOrdID(cl_ord_id))
    msg.setField(fix.LastPx(float(fill_px)))
    msg.setField(fix.LastQty(float(fill_qty)))
    msg.setField(fix.OrderID(order_id))
    msg.setField(fix.OrdStatus("2"))   # Filled
    msg.setField(fix.ExecType("F"))    # Fill
    return msg


# ── Side-by-side comparison ─────────────────────────────────────────────

sep = "=" * 70
print(f"\n{sep}")
print("  QuickFIX Exploration — Manual Pipe-Delimited vs. QuickFIX Library")
print(f"{sep}")

print("\n── Current approach (manual pipe-delimited) ──")
print("  Pros: Human-readable, no C++ deps, logs directly to JSON for frontend")
print("  Cons: No session mgmt, no checksum, no heartbeat, SOH → pipe substitution")

print("\n── QuickFIX approach ──")
print("  Pros: Real FIX engine, auto checksum/BodyLength, per-session seq nums,")
print("        heartbeat/gap-fill, DataDictionary validation")
print("  Cons: SOH delimiter unreadable, C++ SWIG dep, threading model,")
print("        requires FIX DataDictionary XML, log format needs post-processing")

rfq_id = "RFQ-DEMO"
symbol = "TOKEN_A/TOKEN_B"
qty = Decimal("667")
cl_ord_id = "ORD-001"
quote_id = "QT-ABC123"
order_id = "EXEC-XYZ789"

print(f"\n{sep}")
print("  FIX 35=R (Quote Request) Comparison")
print(f"{sep}")

# Manual
manual_r = build_quote_request(rfq_id, symbol, qty, "2", "RESERVE_POOL", 201)
manual_r = manual_r.replace("56=MM_GROUP", "56=MM_ALPHA")
print(f"\n[Manual]  {manual_r}")

# QuickFIX
qf_r = qf_build_quote_request(rfq_id, symbol, qty, "2", "RESERVE_POOL", "MM_ALPHA")
print(f"[QuickFIX] {qf_r.toString()}")

print(f"\n{sep}")
print("  FIX 35=S (Quote) Comparison")
print(f"{sep}")

manual_s = build_quote(rfq_id, quote_id, "MM_ALPHA", "RESERVE_POOL",
                       Decimal("0.86"), Decimal("0.87"), Decimal("500"), 601)
print(f"\n[Manual]  {manual_s}")

qf_s = qf_build_quote(rfq_id, quote_id, "MM_ALPHA", "RESERVE_POOL",
                      Decimal("0.86"), Decimal("0.87"), Decimal("500"))
print(f"[QuickFIX] {qf_s.toString()}")

print(f"\n{sep}")
print("  FIX 35=D (New Order Single) Comparison")
print(f"{sep}")

manual_d = build_new_order_single(cl_ord_id, quote_id, symbol, "2",
                                  Decimal("500"), Decimal("0.86"),
                                  "RESERVE_POOL", "MM_ALPHA", 202)
print(f"\n[Manual]  {manual_d}")

qf_d = qf_build_new_order(cl_ord_id, quote_id, symbol, "2",
                          Decimal("500"), Decimal("0.86"),
                          "RESERVE_POOL", "MM_ALPHA")
print(f"[QuickFIX] {qf_d.toString()}")

print(f"\n{sep}")
print("  FIX 35=8 (Execution Report) Comparison")
print(f"{sep}")

manual_e = build_execution_report(cl_ord_id, order_id, "MM_ALPHA", "RESERVE_POOL",
                                  Decimal("500"), Decimal("0.86"), 602)
print(f"\n[Manual]  {manual_e}")

qf_e = qf_build_exec_report(cl_ord_id, order_id, "MM_ALPHA", "RESERVE_POOL",
                            Decimal("500"), Decimal("0.86"))
print(f"[QuickFIX] {qf_e.toString()}")

# ── Feature gap analysis ────────────────────────────────────────────────

print(f"\n{sep}")
print("  Feature Gap Analysis")
print(f"{sep}")

print("""
  Feature                Manual    QuickFIX    Needed for Demo?
  ─────────────────────  ────────  ──────────  ───────────────
  Tag=value construction   ✓         ✓        Essential
  Checksum (10=)           ✗         ✓ (auto)  Not needed (no real wire)
  BodyLength (9=)          ✗         ✓ (auto)  Not needed
  Heartbeat (35=0)         ✗         ✓ (auto)  Not needed (no real conn)
  Session Logon (35=A)     ✗         ✓ (auto)  Not needed (no real conn)
  Gap Fill / Resend        ✗         ✓ (auto)  Not needed
  Sequence Number Mgmt     Manual    ✓ (auto)  Not needed
  DataDictionary Validate  ✗         ✓         Low value (known format)
  Per-connection Sessions  ✗         ✓         Not needed (MMs in-process)
  Human-readable wire      ✓ (pipe)  ✗ (SOH)   ← CRITICAL for demo UI
  JSON-ready log format    ✓ built-in ✗ needs transform  ← CRITICAL

  Conclusion for this demo:
  The manual approach covers 100% of what the demo actually needs.
  QuickFIX adds 7 features, none of which are exercised by the demo scenario.
  The 2 CRITICAL demo features (readable wire + JSON log) are downgraded.
""")

# ── Migration effort ───────────────────────────────────────────────────

print(f"{sep}")
print("  Migration Effort Estimate")
print(f"{sep}")
print("""
  Phase 1: Rewrite rfq_gateway.py            ~2 days
  Phase 2: Add SessionSettings config         ~0.5 days
  Phase 3: Thread management (init+stop)      ~1 day
  Phase 4: SOH→pipe→JSON log translation      ~1 day
  Phase 5: Frontend compatibility retest      ~0.5 days
  Phase 6: MM Simulator as Acceptor process   ~3-5 days
  ─────────────────────────────────────────   ─────
  Total:                                      ~8-10 days

  Recommended: Only proceed when connecting to external FIX endpoints.
  For current demo scope, manual is the right engineering decision.
""")

# ── Verify QuickFIX can parse the manual messages ──────────────────────

print(f"{sep}")
print("  Compatibility Check — Can QuickFIX parse our messages?")
print(f"{sep}")

# Our pipe-delimited messages are NOT valid QuickFIX (wrong delimiter)
# but we can test field extraction
try:
    qf_r_field = qf_r.getField(fix.QuoteReqID())
    print(f"  ✓ QuickFIX message access works: QuoteReqID(131) = {qf_r_field}")
except Exception as e:
    print(f"  ✗ QuickFIX field access error: {e}")

# QuickFIX auto-generates checksum and bodyLength
try:
    cs = qf_r.getField(fix.CheckSum())
    bl = qf_r.getField(fix.BodyLength())
    print(f"  ✓ QuickFIX auto-computes: BodyLength(9)={bl}, CheckSum(10)={cs}")
except Exception as e:
    print(f"  ℹ QuickFIX headers: {e}")

print()
