# Kaia USDT Micro-Payment & Remittance Wallet

Mobile-first USDT wallet prototype for Kaia. It supports QR payments, payment-link escrow, corridor-based remittance simulation, allowlisted receivers, fee transparency, risk flags, an operational metrics dashboard, browser-wallet signing, production receipt reconciliation, and a Solidity escrow contract.

This repository keeps the original RFQ rebalancing demo as legacy context, but the productized implementation lives in:

- `backend/` - FastAPI, SQLAlchemy, risk engine, payment state machine, ledger, metrics.
- `frontend/` - React/Vite wallet UI for QR, payment links, remittance, dashboard, activity, and EIP-1193 wallet signing.
- `contracts/` - Hardhat Solidity escrow contract, MockUSDT, tests, Kairos deployment/simulation scripts.
- `docs/` - PRD, risk/compliance note, deployment guide, launch verification, capstone alignment.

## Core Flows

- Create invoice -> pay in USDT -> escrow funded -> release or auto-release.
- QR pay with sponsored micro-payment fee model.
- Payment link with escrow reference and URL.
- Production chain mode signs `approve/createPayment/release/refundExpired` in the browser wallet and posts the mined tx hash back to the API.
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
pnpm -C contracts typecheck
pnpm -C frontend test
pnpm -C frontend build
```

## Kaia Deployment

The Hardhat config includes Kairos defaults:

- RPC: `https://public-en-kairos.node.kaia.io`
- Chain ID: `1001`

Deploy escrow after setting environment values from a secret manager or a short-lived shell session. The deploy script writes a JSON manifest under `contracts/deployments/` and prints the Kaiascan verification command.

```bash
pnpm -C contracts deploy:kairos
```

Run a real Kairos escrow simulation after funding the deployer with faucet KAIA and USDT:

```bash
pnpm -C contracts simulate:kairos
```

Use `SIM_ACTION=fund`, then call `/api/payments/{id}/pay` with the funding tx hash, then `SIM_ACTION=release` and call `/api/payments/{id}/release` with the release tx hash to prove backend reconciliation. After deployment, set `ESCROW_CONTRACT_ADDRESS`, `SIMULATE_CHAIN=false`, `SEED_DEMO_DATA=false`, and a production database. Configure static hosting to rewrite `/pay/*` to `index.html`.

## Production Notes

Production startup guardrails refuse unsafe defaults when `APP_ENV=production`: simulation, demo seed data, zero contract addresses, SQLite, localhost origins, and missing API key. This is still not a licensed financial service; before mainnet value, complete KYC/AML, sanctions screening, custody/key recovery policy, fiat on/off-ramp partner contracts, monitoring alerts, formal smart-contract audit, and jurisdiction-specific disclosures.
