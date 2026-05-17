"""
Backend RFQ System Demo
Multi-Asset Reserve Pool Auto-Rebalancing

Replicates the end-to-end simulation from Section 5 of the design document:
  - Pre-trade: 5000 TOKEN_C (WAC $1.20), 2000 TOKEN_B (WAC $1.50)
  - System detects TOKEN_C overweight -> triggers rebalance
  - Broadcasts RFQ to MM_Alpha and MM_Beta via FIX 4.4 protocol
  - Decision Engine applies Waterfall: Multi-Fill (Alpha 500 + Beta 500)
  - Accounting records P&L: +$45.00 + $37.50 = +$82.50 total
  - TOKEN_B WAC updated to $1.50 (2,855 units)

Run: python main.py              (QuickFIX engine, default)
     python main.py --manual     (manual FIX engine)
"""
import sys
from decimal import Decimal

import config
from database.connection import init_db, seed_whitelist, load_market_makers
from services.monitoring_service import MonitoringService
from services.decision_engine import DecisionEngine
from services.rfq_gateway import RFQGateway, use_quickfix, get_fix_engine
from services.accounting_service import AccountingService
from utils.fix_utils import SIDE_SELL

# Default to QuickFIX; fall back to manual if not available
if "--manual" in sys.argv:
    pass  # keep manual
else:
    try:
        use_quickfix()
    except ImportError:
        pass  # silent fallback to manual


def header(title: str):
    width = 72
    print()
    print("  " + "=" * width)
    print(f"    {title}")
    print("  " + "=" * width)


def section(title: str):
    print(f"\n  {'_' * 74}")
    print(f"  [{title}]")
    print(f"  {'_' * 74}")


# ==============================================================================
# SECTION 1 -- Bootstrap
# ==============================================================================

header(f"Backend RFQ System  --  Multi-Asset Reserve Pool Demo  [{get_fix_engine().upper()} FIX Engine]")

Session = init_db("rfq_demo.db")
session = Session()
seed_whitelist(session)
market_makers = load_market_makers(session)
print(f"\n  Database initialised.  Active Market Makers: {[mm.mm_id for mm in market_makers]}")


# ==============================================================================
# SECTION 2 -- Initialise shared state & services
# ==============================================================================

# Mutable shared state (passed by reference to services)
pool_state = {k: Decimal(str(v)) for k, v in config.INITIAL_POOL.items()}
wac_state  = {k: Decimal(str(v)) for k, v in config.INITIAL_WAC.items()}

monitoring = MonitoringService(
    session=session,
    oracle_prices=config.ORACLE_PRICES,
    target_weights=config.TARGET_WEIGHTS,
    pool_state=pool_state,
    wac_state=wac_state,
    deviation_threshold=config.DEVIATION_THRESHOLD,
    price_advantage_threshold=config.PRICE_ADVANTAGE_THRESHOLD,
)
engine     = DecisionEngine(session=session)
gateway    = RFQGateway(session=session, market_makers=market_makers)
accounting = AccountingService(session=session, wac_state=wac_state)


# ==============================================================================
# SECTION 3 -- Pre-trade pool state
# ==============================================================================

section("PRE-TRADE POOL STATE")
monitoring.print_pool_state("Initial Pool Balances")


# ==============================================================================
# SECTION 4 -- Monitoring Service: trigger check
# ==============================================================================

section("MONITORING SERVICE -- Rebalance Trigger Check")

deviations = monitoring.check_deviation()
weights    = monitoring.get_current_weights()

print("\n  Weight deviation analysis:")
for asset, dev in deviations.items():
    status = "BREACH" if abs(dev) > config.DEVIATION_THRESHOLD else "OK"
    print(f"  {asset}: current={float(weights[asset])*100:.2f}%  "
          f"target={float(config.TARGET_WEIGHTS[asset])*100:.1f}%  "
          f"deviation={float(dev)*100:+.2f}%  [{status}]")

should_go, reason = monitoring.should_rebalance()

if not should_go:
    print("\n  No rebalance needed. Exiting.")
    session.close()
    exit(0)

print(f"\n  TRIGGER: {reason}  ->  Initiating rebalance sequence.")

order = monitoring.compute_rebalance_order()
print(f"\n  Rebalance Order: SELL {order['sell_qty']} {order['sell_asset']}"
      f" -> BUY {order['buy_asset']}")


# ==============================================================================
# SECTION 5 -- RFQ Gateway: broadcast Quote Request (FIX 35=R)
# ==============================================================================

section("RFQ GATEWAY -- Step 1: Broadcast Quote Request (FIX 35=R)")

rfq_id = gateway.generate_rfq_id()
symbol = f"{order['sell_asset']}/{order['buy_asset']}"
print(f"\n  RFQ ID: {rfq_id}   Symbol: {symbol}   Qty: {order['sell_qty']}   Side: SELL")
gateway.broadcast_quote_request(rfq_id, symbol, order["sell_qty"], side=SIDE_SELL)


# ==============================================================================
# SECTION 6 -- RFQ Gateway: receive Quotes (FIX 35=S)
# ==============================================================================

section("RFQ GATEWAY -- Step 2: Receive Quotes (FIX 35=S)")

quotes = gateway.simulate_mm_responses(rfq_id, symbol, order["sell_qty"])

print(f"\n  Quote summary:")
print(f"  {'MM':<12} {'Bid Px':>10} {'Qty':>10} {'Reliability':>14}")
print(f"  {'-'*50}")
for q in quotes:
    print(f"  {q['mm_id']:<12} {float(q['bid_px']):>10.4f} {float(q['order_qty']):>10.0f}"
          f" {q['reliability_score']:>14}")


# ==============================================================================
# SECTION 7 -- Decision Engine: rank & waterfall
# ==============================================================================

section("DECISION ENGINE -- Quote Ranking & Waterfall Execution")

ranked = engine.rank_quotes(quotes)

print("\n  Ranked Quotes (Price DESC -> Qty DESC -> Reliability DESC):")
print(f"  {'Rank':>5} {'MM':<12} {'Bid Px':>10} {'Qty':>10} {'Reliability':>14}")
print(f"  {'-'*55}")
for i, q in enumerate(ranked, 1):
    print(f"  {i:>5} {q['mm_id']:<12} {float(q['bid_px']):>10.4f} "
          f"{float(q['order_qty']):>10.0f} {q['reliability_score']:>14}")

fills = engine.waterfall_execute(ranked, order["sell_qty"])

avg_px = engine.calculate_weighted_avg_price(fills)
print(f"\n  Execution plan: {len(fills)} fill(s)  |  "
      f"Fill type: {fills[0]['fill_type']}  |  "
      f"VWAP: {float(avg_px):.4f}")


# ==============================================================================
# SECTION 8 -- Execution loop: New Order Single (35=D) + Execution Report (35=8)
# ==============================================================================

section("ORDER EXECUTION -- FIX 4.4 Handshake per Fill")

total_pnl         = Decimal("0")
total_token_b_qty = Decimal("0")
exec_seq_map      = {"MM_ALPHA": 602, "MM_BETA": 902}

for i, fill in enumerate(fills, 1):
    cl_ord_id = f"ORD-{i:03d}"
    mm_id     = fill["mm_id"]
    fill_qty  = fill["fill_qty"]
    fill_px   = fill["fill_px"]

    print(f"\n  Fill {i}/{len(fills)}  --  {cl_ord_id}  ->  {mm_id}")

    # Step 3: New Order Single (35=D)
    print(f"  Step 3 (35=D) ->")
    gateway.send_new_order(
        cl_ord_id=cl_ord_id,
        mm_id=mm_id,
        quote_id=fill["quote_id"],
        symbol=symbol,
        side=SIDE_SELL,
        qty=fill_qty,
        price=fill_px,
    )

    # Step 4: Execution Report (35=8)
    print(f"  Step 4 (35=8) <-")
    exec_rpt = gateway.receive_execution_report(
        cl_ord_id=cl_ord_id,
        mm_id=mm_id,
        fill_qty=fill_qty,
        fill_px=fill_px,
        seq_num=exec_seq_map.get(mm_id, 999),
    )

    # P&L calculation
    pnl = accounting.compute_pnl_for_fill(
        fill_px=fill_px,
        oracle_price_buy=config.ORACLE_PRICES[order["buy_asset"]],
        wac_sell=wac_state[order["sell_asset"]],
        fill_qty=fill_qty,
    )
    total_pnl += pnl

    # How much TOKEN_B was received
    token_b_received = fill_qty * fill_px
    total_token_b_qty += token_b_received

    print(f"\n  P&L Calculation:")
    print(f"    Sold:     {float(fill_qty):.0f} {order['sell_asset']}  "
          f"@ rate {float(fill_px):.4f} {order['buy_asset']}/{order['sell_asset']}")
    print(f"    Received: {float(token_b_received):.0f} {order['buy_asset']}")
    print(f"    Formula:  ({float(fill_px):.4f} x ${float(config.ORACLE_PRICES[order['buy_asset']]):.2f}"
          f"  -  WAC ${float(wac_state[order['sell_asset']]):.2f})  x  {float(fill_qty):.0f}")
    print(f"    = ({float(fill_px * config.ORACLE_PRICES[order['buy_asset']]):.4f} - "
          f"{float(wac_state[order['sell_asset']]):.4f}) x {float(fill_qty):.0f}"
          f"  =  ${float(pnl):+.2f}")

    # Record to trade ledger
    accounting.record_trade(
        cl_ord_id=cl_ord_id,
        pair_id=symbol,
        direction="SELL",
        exec_price=fill_px,
        exec_volume=fill_qty,
        pnl=pnl,
        settlement_ref=exec_rpt["order_id"],
    )


# ==============================================================================
# SECTION 9 -- Post-trade accounting: WAC update
# ==============================================================================

section("ACCOUNTING SERVICE -- Cost Basis Reset (Acquisition Side)")

buy_asset    = order["buy_asset"]
prev_qty     = config.INITIAL_POOL[buy_asset]
prev_wac     = config.INITIAL_WAC[buy_asset]
market_price = config.ORACLE_PRICES[buy_asset]

print(f"\n  Existing {buy_asset} inventory: {float(prev_qty):,.0f} units @ WAC ${float(prev_wac):.2f}")
print(f"  Newly acquired:               {float(total_token_b_qty):,.0f} units @ oracle ${float(market_price):.2f}")

new_wac = accounting.update_wac(
    asset=buy_asset,
    prev_qty=prev_qty,
    prev_wac=prev_wac,
    added_qty=total_token_b_qty,
    purchase_price=market_price,
)

total_token_b_final = prev_qty + total_token_b_qty
print(f"\n  New WAC = ({float(prev_qty):,.0f} x ${float(prev_wac):.2f} + "
      f"{float(total_token_b_qty):,.0f} x ${float(market_price):.2f}) "
      f"/ {float(total_token_b_final):,.0f}")
print(f"         = ${float(new_wac):.4f}  ({float(total_token_b_final):,.0f} units)")

# Update pool balances
monitoring.apply_trade(
    sell_asset=order["sell_asset"],
    sell_qty=order["sell_qty"],
    buy_asset=buy_asset,
    buy_qty=total_token_b_qty,
)


# ==============================================================================
# SECTION 10 -- Final report
# ==============================================================================

section("TRADE LEDGER -- All Executed Fills")
accounting.get_ledger_summary()

section("POST-TRADE POOL STATE")
monitoring.print_pool_state("Final Pool Balances")

header("SIMULATION COMPLETE")
print(f"\n  Total Realized P&L:  ${float(total_pnl):+.2f} USD")
print(f"  Fills executed:      {len(fills)}")
print(f"  {order['sell_asset']} sold:        {float(order['sell_qty']):,.0f} units")
print(f"  {buy_asset} acquired:    {float(total_token_b_qty):,.0f} units")
print(f"  New {buy_asset} WAC:     ${float(new_wac):.4f}")
print()

session.close()
