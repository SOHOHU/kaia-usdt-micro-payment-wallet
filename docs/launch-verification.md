# Launch Verification

Date: 2026-07-10

## Kairos Faucet And Balances

- Test wallet address: `0x77Ed7f6455FE291728A48785090292e3D10F53Bb`
- Kairos native KAIA faucet balance observed before simulations: about `49.9870423 KAIA`
- Kairos faucet USDT contract: `0xd077a400968890eacc75cdc901f0356c943e4fdb`
- Faucet USDT balance observed after claim: `20.0 USDT`

## Real Kairos Escrow Simulation

Initial smoke:

- Escrow: `0x107AA1313BDee194931D6F2E382a9f870e69738e`
- Amount: `1.0 USDT`
- Fee: `0.0032 USDT`
- Fund tx: `0x84c9e9c2344ab303eba2099a0707f14989a818a1788bd200e97dd5a4f938dd06`
- Release tx: `0x3c1d99d3947ebdbc038e9e2812d6fc6816cd90c3d28e36d1beb6e776908b658a`

Backend production reconciliation smoke:

- Backend-created payment: `pay_3316a47149e5d5e2`
- Payment bytes32: `0x8316f0b0c600c912e446ccddf6d6cb757c4d0ca0263737aad11c13ec8ba8ba4f`
- Escrow: `0x107AA1313BDee194931D6F2E382a9f870e69738e`
- Amount: `3.000000 USDT`
- Fee: `0.029000 USDT`
- Fund tx: `0x068f590b9a10e295a301ab94e363aeb7698c1e68f3f4d8a5dbc39c37b1fe91f2`
- Backend `/pay` result: `FUNDED`
- Release tx: `0x0ee12165ba39f778cc667295678e4c1a351d44d93ce5530096ae246565a5e677`
- Backend `/release` result: `RELEASED`
- Ledger entries: `6`
- Payer USDT after smoke: `16.0`
- Receiver USDT after smoke: `4.0`
- Payer KAIA after smoke: `49.935535385499946623`

## Verification Coverage

- Backend production mode requires tx hashes when `SIMULATE_CHAIN=false`.
- Backend verifies receipt status, escrow event topics/data, payer, receiver, amount, fee, flow, expiry, memo hash, and `payments(bytes32)` contract state.
- Refunds require `PaymentRefunded` proof in production mode.
- Frontend can sign `approve`, `createPayment`, `releasePayment`, and `refundExpired` through an EIP-1193 browser wallet.
- Contract uses OpenZeppelin `SafeERC20`, `ReentrancyGuard`, `Pausable`, and `Ownable2Step`.
