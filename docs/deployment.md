# Deployment Guide

## Backend

1. Copy `.env.example` to `.env`.
2. Set `DATABASE_URL` to a durable database for production.
3. Set `ESCROW_CONTRACT_ADDRESS` after contract deployment.
4. Set `SEED_DEMO_DATA=false` outside local demos.
5. Run:

```bash
python -m pip install -r backend/requirements.txt
python -m uvicorn backend.app.main:app --host 0.0.0.0 --port 8000
```

## Frontend

Set `VITE_API_BASE_URL` if the API is not served from the same origin. Configure static hosting to rewrite `/pay/*` to `index.html` so payment links open the React app.

```bash
pnpm -C frontend build
```

Deploy `frontend/dist` to a static host.

## Contracts

The contract package uses Hardhat and a Kairos network profile.

```bash
pnpm -C contracts test
DEPLOYER_PRIVATE_KEY=... USDT_CONTRACT_ADDRESS=... FEE_TREASURY_ADDRESS=... pnpm -C contracts deploy:kairos
```

After deployment:

1. Configure receiver allowlist with `setReceiverAllowed`.
2. Set `ESCROW_CONTRACT_ADDRESS` in backend.
3. Publish ABI from `contracts/artifacts/contracts/KaiaUsdtEscrow.sol/KaiaUsdtEscrow.json`.
