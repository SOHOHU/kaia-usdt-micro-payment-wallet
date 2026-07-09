# Risk And Compliance Note

## MVP Controls

- Receiver allowlist is required before a payment can be created.
- Corridors are explicit database records and can be disabled.
- QR payments, remittances, and daily sender activity have separate limits.
- Every payment writes an audit trail through `PaymentIntent` and `LedgerEntry`.
- Escrow contract enforces receiver allowlisting and a maximum fee of 1%.
- Simulation endpoints are intended for `SIMULATE_CHAIN=true`; production mode requires mined tx hashes and verifies escrow events plus `payments(bytes32)` contract state before marking payments funded, released, or refunded.
- Browser-wallet signing is wired for `approve`, `createPayment`, `releasePayment`, and `refundExpired`; managed relayers can be added later for sponsored transactions.
- Pausing, two-step ownership transfer, and owner refund exist for emergency operations.

## Risk Flags

- `receiver_not_allowlisted`
- `corridor_disabled`
- `beneficiary_country_mismatch`
- `above_micro_payment_limit`
- `above_remittance_limit`
- `daily_limit_would_be_exceeded`
- `repeated_failed_payments`

## Production Requirements

- KYC/KYB verification for users and businesses.
- Sanctions and wallet screening before transfers.
- Licensed fiat on/off-ramp partners in each jurisdiction.
- Fraud review queue and case-management workflow.
- Formal custody, recovery, and key-management policy.
- Monitoring alerts for failure rate, unusual volume, contract pause, and RPC degradation.
- Event indexer with confirmation depth, backfill, log uniqueness, and drift alerts.
- External smart-contract audit before mainnet use.
