# Deployment Guide

## Backend

1. Copy `.env.example` to `.env`.
2. Set `APP_ENV=production`, `API_KEY`, and `DATABASE_URL` to a durable database for production.
3. Set `ESCROW_CONTRACT_ADDRESS` after contract deployment.
4. Set `SEED_DEMO_DATA=false` outside local demos.
5. Run:

```bash
python -m pip install -r backend/requirements.txt
python -m uvicorn backend.app.main:app --host 0.0.0.0 --port 8000
```

## Frontend

Set `VITE_API_BASE_URL` if the API is not served from the same origin. Configure static hosting to rewrite `/pay/*` to `index.html` so payment links open the React app.
For an internal deployment that uses the backend API-key guard, set `VITE_API_KEY` from a controlled environment; public consumer deployments should replace this with user authentication before launch.

```bash
pnpm -C frontend build
```

Deploy `frontend/dist` to a static host.

## Contracts

The contract package uses Hardhat and a Kairos network profile.

```bash
pnpm -C contracts test
pnpm -C contracts deploy:kairos
pnpm -C contracts verify:kairos <escrow-address> <usdt-address> <fee-treasury> <max-fee-bps>
```

Deployment writes a manifest to `contracts/deployments/<network>-<escrow>.json`.

For an end-to-end Kairos smoke test with the faucet USDT token:

```bash
pnpm -C contracts simulate:kairos
```

For backend reconciliation, create a payment first and pass its QR payload into the simulation:

```bash
SIM_ACTION=fund \
SIM_PAYMENT_ID_BYTES32=<paymentIdBytes32> \
SIM_AMOUNT_USDT=<amount> \
SIM_FEE_USDT=<fee> \
SIM_EXPIRES_AT=<expiresAtUnix> \
SIM_MEMO_HASH=<memoHash> \
SIM_RECEIVER_ADDRESS=<receiver> \
ESCROW_CONTRACT_ADDRESS=<escrow> \
pnpm -C contracts simulate:kairos
```

Post the printed `fundTx` to `/api/payments/{id}/pay`, then run `SIM_ACTION=release` with the same `SIM_PAYMENT_ID_BYTES32` and post the printed `releaseTx` to `/api/payments/{id}/release`.

After deployment:

1. Configure receiver allowlist with `setReceiverAllowed`.
2. Set `ESCROW_CONTRACT_ADDRESS` in backend.
3. Publish ABI from `contracts/artifacts/contracts/KaiaUsdtEscrow.sol/KaiaUsdtEscrow.json`.
4. Use a dedicated paid RPC endpoint for commercial traffic; public RPC endpoints are suitable for development and testing.
