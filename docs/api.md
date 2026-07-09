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

`POST /api/payments/{payment_id}/pay` is a simulation helper when `SIMULATE_CHAIN=true`. With `SIMULATE_CHAIN=false`, the backend refuses unverified tx hashes until a chain-event verifier/relayer is configured.
