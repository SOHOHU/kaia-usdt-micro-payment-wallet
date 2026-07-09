# Kaia USDT Micro-Payment & Remittance Wallet

Mobile-first USDT wallet prototype for Kaia. It supports QR payments, payment-link escrow, corridor-based remittance simulation, allowlisted receivers, fee transparency, risk flags, an operational metrics dashboard, and a Solidity escrow contract.

This repository keeps the original RFQ rebalancing demo as legacy context, but the productized implementation lives in:

- `backend/` - FastAPI, SQLAlchemy, risk engine, payment state machine, ledger, metrics.
- `frontend/` - React/Vite wallet UI for QR, payment links, remittance, dashboard, and activity.
- `contracts/` - Hardhat Solidity escrow contract, MockUSDT, tests, Kairos deployment script.
- `docs/` - PRD, risk/compliance note, deployment guide, capstone alignment.

## Core Flows

- Create invoice -> pay in USDT -> escrow funded -> release or auto-release.
- QR pay with sponsored micro-payment fee model.
- Payment link with escrow reference and URL.
- Remittance simulation for KR -> PH, KR -> TH, KR -> JP, and KR -> VN.
- Dashboard metrics: volume, average cost, success rate, ETA, flow-level success, and 10-user usability target.

## Quick Start

Backend:

```bash
python -m pip install -r backend/requirements.txt
python -m uvicorn backend.app.main:app --reload --port 8000
```

Frontend:

```bash
pnpm install
pnpm -C frontend dev
```

Contracts:

```bash
pnpm -C contracts test
```

Open the app at `http://localhost:5173`.

## Test Matrix

```bash
python -m pytest backend/tests -q
pnpm -C contracts test
pnpm -C frontend test
pnpm -C frontend build
```

## Kaia Deployment

The Hardhat config includes Kairos defaults:

- RPC: `https://public-en-kairos.node.kaia.io`
- Chain ID: `1001`

Deploy escrow after setting `.env` values:

```bash
DEPLOYER_PRIVATE_KEY=... USDT_CONTRACT_ADDRESS=... FEE_TREASURY_ADDRESS=... pnpm -C contracts deploy:kairos
```

After deployment, set `ESCROW_CONTRACT_ADDRESS`, `SIMULATE_CHAIN=false`, and `SEED_DEMO_DATA=false` for production-like environments. Configure static hosting to rewrite `/pay/*` to `index.html`.

## Production Notes

This is a complete MVP prototype, not a licensed financial service. Before production, add real KYC/AML, sanctions screening, custody/key recovery policy, fiat on/off-ramp partner contracts, monitoring alerts, formal smart-contract audit, and jurisdiction-specific disclosures.
