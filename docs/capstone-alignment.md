# Capstone Alignment

The provided reports describe a FIX-based RFQ rebalancing backend with four useful ideas:

- Monitoring service for triggers and metrics.
- Decision/risk logic for whether an action should proceed.
- Gateway layer for execution.
- Accounting ledger for traceability and cumulative reporting.

This product keeps those ideas but applies them to the Kaia USDT wallet target from the reference images:

| Report Concept | Product Implementation |
| --- | --- |
| Monitoring Service | `/api/metrics`, flow success rates, ETA, cost target, usability target |
| Decision Engine | `RiskEngine` with corridor, allowlist, limit, and failed-payment checks |
| RFQ Gateway | `ChainGateway` simulation plus Solidity escrow deployment path |
| Accounting Service | `LedgerEntry` records for debit, escrow credit, fee accrual, release, refund |
| Cumulative P&L dashboard | Cumulative volume, fees, success rate, and flow-level dashboard |

The original RFQ demo remains in the repository for reference. The productionized wallet implementation is intentionally separated into `backend`, `frontend`, and `contracts` so it can be deployed and tested independently.

