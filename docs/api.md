# API Summary

## User And Setup

- `GET /health`
- `GET /api/config`
- `GET /api/users/demo`
- `GET /api/corridors`
- `GET /api/beneficiaries`

## Payments

- `POST /api/remittance/quote`
- `POST /api/payments`
- `GET /api/payments`
- `GET /api/payments/by-slug/{payment_slug}`
- `GET /api/payments/{payment_id}`
- `POST /api/payments/{payment_id}/pay`
- `POST /api/payments/{payment_id}/release`
- `POST /api/payments/{payment_id}/refund`
- `GET /api/payments/{payment_id}/ledger`

## Operations

- `GET /api/metrics`
- `GET /api/compliance/risk-note`

Payment statuses are `PENDING`, `FUNDED`, `RELEASED`, `REFUNDED`, `EXPIRED`, and `FAILED`.

`POST /api/payments/{payment_id}/pay`, `/release`, and `/refund` accept `{ "tx_hash": "0x..." }`. With `SIMULATE_CHAIN=true`, the tx hash may be omitted for local demos. With `SIMULATE_CHAIN=false`, the backend checks the tx receipt, escrow event topics/data, payer/receiver, amount, fee, flow, expiry, memo hash, and `payments(bytes32)` state before mutating the ledger.
