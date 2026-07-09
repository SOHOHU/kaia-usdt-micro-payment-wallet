# Product Requirements

## Goal

Build a mobile-first Kaia USDT wallet for non-crypto users in Asia. The product enables sub-dollar micro-payments and low-fee wallet-to-wallet remittances for migrant workers, students, and travelers.

## MVP Scope

- Simplified onboarding with no seed phrase shown by default.
- USDT QR payments on Kaia.
- Payment links backed by escrow and optional auto-release.
- Remittance simulation for KR -> PH, KR -> TH, KR -> JP, and KR -> VN.
- Transparent quote preview: amount, fee, total debit, FX estimate, and ETA.
- Receiver allowlist, per-flow limits, daily limits, and risk flags.
- Metrics dashboard for cost, time, success rate, volume, and usability study completion.
- Solidity escrow contract deployable to Kaia Kairos.

## Success Criteria

- End-to-end simulated transfer completes from payment creation through release.
- Average total simulated cost stays below 0.5%.
- QR, payment link, and remittance flows are all demonstrable.
- Dashboard reports cumulative metrics, not just current-session values.
- At least 10 usability study records complete the core flow.

## Non-Goals For MVP

- Real fiat on/off-ramp movement.
- Production custody or account recovery.
- Licensed remittance operation.
- Real sanctions/KYC provider integration.

