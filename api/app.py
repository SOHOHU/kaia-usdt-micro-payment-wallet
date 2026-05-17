"""
FastAPI Application -- RFQ System Dashboard Backend

Endpoints:
  GET  /                       -> serve dashboard HTML
  GET  /api/pool               -> current pool state + weights
  GET  /api/market-makers      -> MM whitelist
  GET  /api/quotes             -> quote history (last 50)
  GET  /api/trades             -> trade ledger (all fills)
  POST /api/rebalance          -> run one full rebalance cycle
  POST /api/reset              -> reset pool to initial state (for demo)
  POST /api/simulate-trading   -> randomly shift balances to create imbalance

Run: uvicorn api.app:app --reload --port 8000
"""
import random
from decimal import Decimal
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

import config
from database.connection import init_db, seed_whitelist, load_market_makers
from database.models import QuoteHistory, TradeLedger
from services.monitoring_service import MonitoringService
from services.decision_engine import DecisionEngine
from services.rfq_gateway import RFQGateway, use_quickfix, get_fix_engine
from services.accounting_service import AccountingService
from services.mm_simulator import create_default_simulators
from utils.fix_utils import SIDE_SELL

# ==============================================================================
# Application state
# ==============================================================================

# Default to QuickFIX engine; fall back to manual if not installed
try:
    use_quickfix()
except ImportError:
    pass

Session = init_db("rfq_demo.db")
_session = Session()
seed_whitelist(_session)

pool_state: dict = {k: Decimal(str(v)) for k, v in config.INITIAL_POOL.items()}
wac_state:  dict = {k: Decimal(str(v)) for k, v in config.INITIAL_WAC.items()}
rebalance_count: int = 0

# ==============================================================================
# FastAPI app
# ==============================================================================

app = FastAPI(title="RFQ System Dashboard", version="1.0")

STATIC_DIR = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# ── Helpers ────────────────────────────────────────────────────────────────

def _pool_snapshot() -> dict:
    total_usd = sum(
        float(pool_state[a]) * float(config.ORACLE_PRICES[a])
        for a in pool_state
    )
    assets = []
    for asset, qty in pool_state.items():
        usd_val  = float(qty) * float(config.ORACLE_PRICES[asset])
        weight   = usd_val / total_usd if total_usd > 0 else 0
        target   = float(config.TARGET_WEIGHTS[asset])
        deviation = (weight - target) / target if target > 0 else 0
        assets.append({
            "asset":        asset,
            "qty":          float(qty),
            "oracle_price": float(config.ORACLE_PRICES[asset]),
            "usd_value":    round(usd_val, 2),
            "weight":       round(weight * 100, 2),
            "target":       round(target * 100, 1),
            "deviation":    round(deviation * 100, 2),
            "wac":          float(wac_state.get(asset, 0)),
        })
    return {"total_usd": round(total_usd, 2), "assets": assets}


# ── Routes ─────────────────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
async def index():
    return (STATIC_DIR / "index.html").read_text(encoding="utf-8")


@app.get("/api/pool")
async def get_pool():
    return _pool_snapshot()


@app.get("/api/market-makers")
async def get_market_makers():
    return [
        {"mm_id": mm.mm_id, "name": mm.name, "socket_address": mm.socket_address,
         "status": mm.status, "reliability_score": mm.reliability_score}
        for mm in load_market_makers(_session)
    ]


@app.get("/api/fix-engine")
async def get_fix_engine_status():
    return {"engine": get_fix_engine()}


@app.post("/api/fix-engine/toggle")
async def toggle_fix_engine():
    """Switch between manual and QuickFIX FIX engine backends."""
    current = get_fix_engine()
    if current == "manual":
        try:
            use_quickfix()
            return {"engine": "quickfix", "switched": True}
        except ImportError as e:
            raise HTTPException(status_code=400, detail=f"QuickFIX not available: {e}")
    else:
        global _fix_manual_mode
        from utils.fix_utils import (
            build_quote_request, build_quote, build_new_order_single,
            build_execution_report, new_id,
        )
        import services.rfq_gateway as gw
        gw.build_quote_request = build_quote_request
        gw.build_quote = build_quote
        gw.build_new_order_single = build_new_order_single
        gw.build_execution_report = build_execution_report
        gw.new_id = new_id
        gw._FIX_ENGINE = "manual"
        return {"engine": "manual", "switched": True}


@app.get("/api/quotes")
async def get_quotes():
    rows = (_session.query(QuoteHistory)
            .order_by(QuoteHistory.received_at.desc()).limit(50).all())
    return [{"quote_id": r.quote_id, "rfq_id": r.rfq_id, "mm_id": r.mm_id,
             "symbol": r.symbol, "bid_px": float(r.bid_px) if r.bid_px else None,
             "offer_px": float(r.offer_px) if r.offer_px else None,
             "order_qty": float(r.order_qty), "status": r.status,
             "received_at": str(r.received_at)} for r in rows]


@app.get("/api/trades")
async def get_trades():
    rows = _session.query(TradeLedger).order_by(TradeLedger.entry_id.desc()).all()
    return [{"entry_id": r.entry_id, "cl_ord_id": r.cl_ord_id, "pair_id": r.pair_id,
             "direction": r.direction, "exec_price": float(r.exec_price),
             "exec_volume": float(r.exec_volume),
             "cost_basis_prev": float(r.cost_basis_prev),
             "realized_pnl": float(r.realized_pnl),
             "settlement_ref": r.settlement_ref} for r in rows]


@app.get("/api/pnl")
async def get_pnl():
    """Return cumulative and per-session P&L from the trade ledger (historical)."""
    rows = _session.query(TradeLedger).order_by(TradeLedger.entry_id.asc()).all()
    total_pnl = sum(r.realized_pnl for r in rows)
    sessions = {}
    for r in rows:
        key = r.pair_id
        if key not in sessions:
            sessions[key] = {"pair_id": key, "pnl": 0, "trade_count": 0}
        sessions[key]["pnl"] += r.realized_pnl
        sessions[key]["trade_count"] += 1
    return {
        "cumulative_pnl": round(total_pnl, 4),
        "trade_count": len(rows),
        "sessions": list(sessions.values()),
    }


# ── Rebalance ──────────────────────────────────────────────────────────────

@app.post("/api/rebalance")
async def run_rebalance(seed: Optional[int] = None):
    global rebalance_count

    session = Session()
    try:
        mms        = load_market_makers(session)
        simulators = create_default_simulators(config.ORACLE_PRICES, seed=seed)

        monitoring = MonitoringService(
            session=session, oracle_prices=config.ORACLE_PRICES,
            target_weights=config.TARGET_WEIGHTS, pool_state=pool_state,
            wac_state=wac_state, deviation_threshold=config.DEVIATION_THRESHOLD,
            price_advantage_threshold=config.PRICE_ADVANTAGE_THRESHOLD,
        )
        engine     = DecisionEngine(session=session)
        gateway    = RFQGateway(session=session, market_makers=mms,
                                simulators=simulators, verbose=False)
        accounting = AccountingService(session=session, wac_state=wac_state)

        should_go, reason = monitoring.should_rebalance()
        if not should_go:
            return {"triggered": False,
                    "message": "Pool is balanced — use Simulate Trading to create imbalance",
                    "pool": _pool_snapshot()}

        order  = monitoring.compute_rebalance_order()
        symbol = f"{order['sell_asset']}/{order['buy_asset']}"

        rfq_id = gateway.generate_rfq_id()
        gateway.broadcast_quote_request(rfq_id, symbol, order["sell_qty"], side=SIDE_SELL)
        quotes = gateway.simulate_mm_responses(rfq_id, symbol, order["sell_qty"])
        if not quotes:
            raise HTTPException(status_code=500, detail="No quotes received")

        ranked = engine.rank_quotes(quotes)
        fills  = engine.waterfall_execute(ranked, order["sell_qty"])

        total_pnl     = Decimal("0")
        total_buy_qty = Decimal("0")
        fill_results  = []

        for i, fill in enumerate(fills, 1):
            cl_ord_id = f"ORD-{rebalance_count:03d}-{i:02d}"
            gateway.send_new_order(
                cl_ord_id=cl_ord_id, mm_id=fill["mm_id"],
                quote_id=fill["quote_id"], symbol=symbol,
                side=SIDE_SELL, qty=fill["fill_qty"], price=fill["fill_px"],
            )
            exec_rpt = gateway.receive_execution_report(
                cl_ord_id=cl_ord_id, mm_id=fill["mm_id"],
                fill_qty=fill["fill_qty"], fill_px=fill["fill_px"],
            )
            oracle_buy = config.ORACLE_PRICES[order["buy_asset"]]
            wac_sell_val = wac_state[order["sell_asset"]]
            pnl = accounting.compute_pnl_for_fill(
                fill_px=fill["fill_px"],
                oracle_price_buy=oracle_buy,
                wac_sell=wac_sell_val,
                fill_qty=fill["fill_qty"],
            )
            accounting.record_trade(
                cl_ord_id=cl_ord_id, pair_id=symbol, direction="SELL",
                exec_price=fill["fill_px"], exec_volume=fill["fill_qty"],
                pnl=pnl, settlement_ref=exec_rpt["order_id"],
            )
            buy_received   = fill["fill_qty"] * fill["fill_px"]
            total_pnl     += pnl
            total_buy_qty += buy_received
            usd_per_unit = fill["fill_px"] * oracle_buy
            fill_results.append({
                "cl_ord_id": cl_ord_id, "mm_id": fill["mm_id"],
                "fill_qty": float(fill["fill_qty"]), "fill_px": float(fill["fill_px"]),
                "buy_qty": float(buy_received), "fill_type": fill["fill_type"],
                "pnl": float(pnl),
                "pnl_trace": {
                    "formula": f"({float(fill['fill_px']):.4f} x ${float(oracle_buy):.2f}  -  WAC ${float(wac_sell_val):.2f})  x  {float(fill['fill_qty']):.0f}",
                    "usd_received_per_unit": float(usd_per_unit),
                    "wac_sell": float(wac_sell_val),
                    "pnl_per_unit": float(pnl / fill["fill_qty"] if fill["fill_qty"] > 0 else 0),
                },
            })

        buy_asset = order["buy_asset"]
        new_wac = accounting.update_wac(
            asset=buy_asset, prev_qty=pool_state[buy_asset],
            prev_wac=wac_state[buy_asset], added_qty=total_buy_qty,
            purchase_price=config.ORACLE_PRICES[buy_asset],
        )
        monitoring.apply_trade(
            sell_asset=order["sell_asset"], sell_qty=order["sell_qty"],
            buy_asset=buy_asset,           buy_qty=total_buy_qty,
        )
        rebalance_count += 1

        return {
            "triggered": True, "reason": reason, "rfq_id": rfq_id,
            "symbol": symbol, "sell_qty": float(order["sell_qty"]),
            "fills": fill_results, "total_pnl": float(total_pnl),
            "new_wac": float(new_wac), "buy_qty_total": float(total_buy_qty),
            "fix_log": gateway.log, "pool": _pool_snapshot(),
            "ranked_quotes": [
                {"mm_id": q["mm_id"], "bid_px": float(q["bid_px"]),
                 "order_qty": float(q["order_qty"]),
                 "reliability_score": q["reliability_score"]}
                for q in ranked
            ],
        }
    finally:
        session.close()


# ── Reset (demo helper) ────────────────────────────────────────────────────

@app.post("/api/reset")
async def reset_pool():
    """Reset pool and WAC to initial state, clear all trade/quote history."""
    global pool_state, wac_state, rebalance_count, _session

    # Reset in-memory state
    pool_state.clear()
    pool_state.update({k: Decimal(str(v)) for k, v in config.INITIAL_POOL.items()})
    wac_state.clear()
    wac_state.update({k: Decimal(str(v)) for k, v in config.INITIAL_WAC.items()})
    rebalance_count = 0

    # Clear DB history tables
    _session.query(TradeLedger).delete()
    _session.query(QuoteHistory).delete()
    _session.commit()

    return {"message": "Pool reset to initial state", "pool": _pool_snapshot()}


# ── Simulate trading (demo helper) ────────────────────────────────────────

@app.post("/api/simulate-trading")
async def simulate_trading():
    """
    Simulate asymmetric user trading flows that cause pool imbalance.
    Randomly picks one asset to drain and one to fill, mimicking real user trades.
    """
    assets = list(pool_state.keys())
    rng = random.Random()

    # Pick a random asset to drain (sell pressure from users)
    drain_asset = rng.choice(assets)
    # Drain 20-35% of its current balance
    drain_ratio = Decimal(str(rng.uniform(0.20, 0.35)))
    drained_units = (pool_state[drain_asset] * drain_ratio).quantize(Decimal("1"))

    # Convert to USD and add to a different asset
    drained_usd = drained_units * config.ORACLE_PRICES[drain_asset]
    fill_asset = rng.choice([a for a in assets if a != drain_asset])
    added_units = (drained_usd / config.ORACLE_PRICES[fill_asset]).quantize(Decimal("1"))

    pool_state[drain_asset] -= drained_units
    pool_state[fill_asset]  += added_units

    # Update WAC for the fill_asset: new units acquired at oracle (fair market) price
    prev_wac_fill = wac_state[fill_asset]
    prev_qty_fill = pool_state[fill_asset] - added_units
    if prev_qty_fill > 0:
        total_value = prev_qty_fill * prev_wac_fill + added_units * config.ORACLE_PRICES[fill_asset]
        wac_state[fill_asset] = total_value / pool_state[fill_asset]

    # Check what deviations look like now
    monitoring = MonitoringService(
        session=_session, oracle_prices=config.ORACLE_PRICES,
        target_weights=config.TARGET_WEIGHTS, pool_state=pool_state,
        wac_state=wac_state, deviation_threshold=config.DEVIATION_THRESHOLD,
        price_advantage_threshold=config.PRICE_ADVANTAGE_THRESHOLD,
    )
    should_go, reason = monitoring.should_rebalance()

    return {
        "message": f"Simulated trading: drained {float(drained_units):.0f} {drain_asset}, "
                   f"added {float(added_units):.0f} {fill_asset}",
        "rebalance_needed": should_go,
        "reason": reason,
        "pool": _pool_snapshot(),
    }
