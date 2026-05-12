# Development Challenges & Findings

## Architecture Decisions

### 1. In-Memory Shared State for Pool/WAC
The pool balances (`pool_state`) and Weighted Average Cost (`wac_state`) are held as module-level mutable dicts in `api/app.py` and as local variables in `main.py`. SQLite persists only the trade ledger and quote history, not the running pool state.

**Rationale**: For a demo, in-memory state is simpler and avoids ORM round-trips. In production, pool state would live in a persistent store with transaction-level isolation.

### 2. Dual Demo Mode (CLI + Web API)
The system supports two run paths:
- **CLI** (`main.py`): Hardcoded quote values matching the design document exactly for reproducible demos.
- **Web API** (`api/app.py`): Dynamic `MarketMakerSimulator` instances for interactive dashboard exploration.

**Rationale**: The CLI guarantees deterministic output matching the spec; the web mode demonstrates the system under varying market conditions.

### 3. FIX 4.4 as Pipe-Delimited Strings
FIX messages use `|` as delimiteer instead of the standard SOH (`\x01`).

**Rationale**: Human readability for a demo. In production, SOH delimiters and proper FIX engine libraries would be used.

---

## P&L Formula & Verification

### Formula
```
realized_pnl = (fill_px * oracle_price_buy_asset - wac_sell_asset) * fill_qty
```

where:
- `fill_px` = exchange rate (units of buy_asset per unit of sell_asset)
- `oracle_price_buy_asset` = fair market USD price of the buy asset
- `wac_sell_asset` = weighted average cost in USD of the sell asset
- `fill_qty` = units of sell_asset disposed

### Verification (CLI Demo Trace)
The CLI demo sells TOKEN_A (WAC $1.80, oracle $2.00) at rates of 0.86 and 0.85 TOKEN_B (oracle $1.50) per TOKEN_A:

| Fill | Rate (TOKEN_B/TOKEN_A) | USD Received/Unit | WAC | Qty | P&L |
|------|----------------------|-------------------|-----|-----|------|
| MM_Alpha | 0.8600 | $1.2900 | $1.80 | 500 | (1.29 - 1.80) x 500 = **-$255.00** |
| MM_Beta  | 0.8500 | $1.2750 | $1.80 | 167 | (1.275 - 1.80) x 167 = **-$87.67** |
| **Total** | | | | | **-$342.68** |

This negative P&L is correct — TOKEN_A was acquired at $1.80/unit but only fetched $1.29-$1.275/unit of TOKEN_B equivalent value. A loss is expected when selling overweight positions at unfavorable rates.

### WAC Formula
```
new_wac = (prev_qty * prev_wac + added_qty * oracle_price) / total_qty
```
The acquisition side's cost basis is reset to Fair Market Value (oracle price), preventing double-counting of profit across rebalancing cycles.

### Key Finding: WAC in Simulate-Trading
The `POST /api/simulate-trading` endpoint randomly drains one asset and fills another. **Initially**, this did not update the WAC for the filled asset, causing stale cost-basis data. **Fix applied**: The fill_asset's WAC is now updated using the oracle price as the cost basis for the newly added units. This ensures subsequent P&L calculations remain accurate.

---

## Key Challenges

### 1. Waterfall Execution Tier-Order Sensitivity
The 3-tier ranking (price > quantity > reliability) works well when MM behaviors differ. However, if MMs have identical pricing, the fallback tiers can produce arbitrary orderings. A more robust approach would be to apply a randomized tiebreaker with fractional allocation for truly identical quotes.

### 2. SQLite Schema Migration
`init_db()` drops and recreates all tables on every startup. This is fine for a demo but would destroy data in production. A migration framework (Alembic) would be needed for real deployments.

### 3. Monotonic Sequence Numbers
FIX 4.4 requires strictly increasing sequence numbers (`34=`). The current implementation uses a simple incrementing counter stored per `RFQGateway` instance. In production, sequence numbers must persist across restarts and be unique per session (per FIX connection).

### 4. Market Maker Simulation Realism
The `MarketMakerSimulator` derives bid prices from oracle rates using random spreads. While this creates realistic-looking quote competition, real MMs base quotes on order books, inventory risk, and market depth — not just oracle prices.

### 5. Session Management
The web API uses a module-level `_session` for quick reads but creates new sessions for rebalance operations. This prevents session-state pollution but adds complexity. In production, a connection pool with proper session lifecycle management is recommended.

---

## Solution References

| Section | File | Line | Description |
|---|---|---|---|
| P&L Computation | `services/accounting_service.py` | 31-47 | `compute_pnl_for_fill()` |
| WAC Update | `services/accounting_service.py` | 66-82 | `update_wac()` - Mark-to-Market principle |
| P&L Trace | `api/app.py` | 194-200 | Per-fill `pnl_trace` in API response |
| Historical P&L | `api/app.py` | 126-142 | `GET /api/pnl` endpoint |
| Simulate-Trading WAC Fix | `api/app.py` | 275-281 | WAC update on simulated token addition |
| Historical P&L UI | `api/static/index.html` | 210-228 | Cumulative P&L strip |
| P&L Trace UI | `api/static/index.html` | 427-471 | Per-swap P&L breakdown table |
| QuickFIX Engine | `services/fix_engine.py` | 1-195 | Typed FIX message builders, SOH→pipe converter |
| QuickFIX Comparison | `tools/compare_engines.py` | — | 6-dimension side-by-side engine comparison |
| QuickFIX Exploration | `tools/quickfix_exploration.py` | — | Original PoC (message construction comparison) |
| Engine Toggle (API) | `api/app.py` | GET/POST `/api/fix-engine` | Runtime engine switching endpoint |
| Engine Toggle (CLI) | `main.py` | 27-33 | `--manual` flag to fall back to manual engine |

---

## QuickFIX Engine Integration

### Objective

Replaced the manual pipe-delimited FIX message construction with the [QuickFIX](https://pypi.org/project/quickfix/) engine (`quickfix==1.16.0`) for typed field construction and validation — while keeping the human-readable pipe (`|`) output format for the frontend.

### Architecture

| Layer | File | Role |
|---|---|---|
| QuickFIX wrapper | `services/fix_engine.py` | Typed message builders, SOH→pipe converter, DataDictionary validation |
| Gateway switch | `services/rfq_gateway.py` | `use_quickfix()` swaps engine at runtime; module-level aliases so class methods see the active engine |
| API toggle | `api/app.py` | `GET /api/fix-engine` reports current engine; `POST /api/fix-engine/toggle` switches |
| CLI flag | `main.py` | `--manual` falls back to manual engine; default is QuickFIX |

### What QuickFIX Adds Over Manual

| Feature | Why It Matters |
|---|---|
| Typed field construction (`fix.QuoteReqID()`) | Field tags, types, and enum values validated by DataDictionary — raw strings can't be validated |
| BodyLength (9=) + CheckSum (10=) | Required by the FIX 4.4 spec for any real wire connection |

### What We Deliberately Skipped

These QuickFIX features are not exercised because MMs remain in-process Python objects:

- TCP socket I/O (`SocketInitiator` / `SocketAcceptor`)
- Session logon/logout handshake (35=A)
- Heartbeat (35=0) and gap fill / resend
- Per-session sequence number persistence (FileStore)

All of these become necessary when connecting to real external FIX endpoints — no code changes needed in the business logic layer, only in the transport layer.

### SOH → Pipe Conversion

QuickFIX produces SOH (`\x01`) delimited messages internally. `fix_engine.py` converts to pipe (`|`) for frontend readability, stripping transport-only tags (9= BodyLength, 10= CheckSum) that have no meaning in a demo context.

```
QuickFIX raw:  8=FIX.4.4\x019=83\x0135=R...\x0110=163
     ↓ _soh_to_pipe() strips 9=, 10=
Output to UI:  8=FIX.4.4|35=R|34=201|49=RESERVE_POOL|56=MM_ALPHA|...
```

### Verification

Both engines produce identical tag sets and P&L output across all four message types (35=R, 35=S, 35=D, 35=8). Comparison script with six detailed sections:

```bash
source .venv/bin/activate && python3 tools/compare_engines.py
```

### Decision

**Integrated at the message-construction layer as the default engine.** Full TCP session engine integration is deferred until real FIX endpoint connectivity is required. The architecture supports a one-line switch (`use_quickfix()`) when that day comes.
