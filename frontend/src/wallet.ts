import { BrowserProvider, Contract, parseUnits } from "ethers";
import type { AppConfig, Payment } from "./types";

type EthereumProvider = {
  request: (args: { method: string; params?: unknown[] }) => Promise<unknown>;
};

declare global {
  interface Window {
    ethereum?: EthereumProvider;
  }
}

const ZERO_ADDRESS = "0x0000000000000000000000000000000000000000";

const USDT_ABI = ["function approve(address spender,uint256 amount) returns (bool)"];
const ESCROW_ABI = [
  "function createPayment(bytes32 paymentId,address receiver,uint256 amount,uint256 quotedFee,uint64 expiresAt,bytes32 memoHash,uint8 flow,bool autoRelease) returns (uint256)",
  "function releasePayment(bytes32 paymentId)",
  "function refundExpired(bytes32 paymentId)"
];

function requirePayload(payment: Payment) {
  const payload = payment.qr_payload || {};
  const tokenContract = String(payload.tokenContract || "");
  const escrowContract = String(payload.escrowContract || "");
  const paymentIdBytes32 = String(payload.paymentIdBytes32 || payment.escrow_reference || "");
  const receiver = String(payload.receiver || payment.receiver_address);
  const amount = String(payload.amount || payment.amount_usdt);
  const fee = String(payload.fee || payment.fee_usdt);
  const expiresAt = Number(payload.expiresAtUnix);
  const memoHash = String(payload.memoHash || "");
  const flow = Number(payload.flow ?? (payment.flow_type === "QR" ? 0 : payment.flow_type === "LINK" ? 1 : 2));
  const autoRelease = Boolean(payload.autoRelease ?? payment.auto_release);

  if (!tokenContract || !escrowContract || escrowContract === ZERO_ADDRESS) {
    throw new Error("Escrow contract is not configured");
  }
  if (!paymentIdBytes32 || !receiver || !Number.isFinite(expiresAt) || !memoHash) {
    throw new Error("Payment payload is missing contract fields");
  }

  return {
    tokenContract,
    escrowContract,
    paymentIdBytes32,
    receiver,
    amount: parseUnits(amount, 6),
    fee: parseUnits(fee, 6),
    expiresAt,
    memoHash,
    flow,
    autoRelease
  };
}

async function signerFor(config: AppConfig) {
  if (!window.ethereum) {
    throw new Error("Browser wallet not found");
  }
  const provider = new BrowserProvider(window.ethereum);
  await provider.send("eth_requestAccounts", []);
  await ensureNetwork(config, provider);
  return provider.getSigner();
}

async function ensureNetwork(config: AppConfig, provider: BrowserProvider) {
  const network = await provider.getNetwork();
  if (Number(network.chainId) === config.kaia_chain_id) return;

  const chainId = `0x${config.kaia_chain_id.toString(16)}`;
  try {
    await provider.send("wallet_switchEthereumChain", [{ chainId }]);
  } catch (error) {
    const code = typeof error === "object" && error && "code" in error ? Number(error.code) : 0;
    if (code !== 4902) throw error;
    await provider.send("wallet_addEthereumChain", [
      {
        chainId,
        chainName: config.kaia_chain_id === 1001 ? "Kaia Kairos" : "Kaia",
        nativeCurrency: { name: "KAIA", symbol: "KAIA", decimals: 18 },
        rpcUrls: [config.kaia_rpc_url],
        blockExplorerUrls: [
          config.kaia_chain_id === 1001 ? "https://kairos.kaiascan.io" : "https://kaiascan.io"
        ]
      }
    ]);
  }
}

export async function connectWallet(config: AppConfig) {
  const signer = await signerFor(config);
  return signer.getAddress();
}

export async function fundPaymentWithWallet(payment: Payment, config: AppConfig) {
  const payload = requirePayload(payment);
  const signer = await signerFor(config);
  const token = new Contract(payload.tokenContract, USDT_ABI, signer);
  const escrow = new Contract(payload.escrowContract, ESCROW_ABI, signer);
  const total = payload.amount + payload.fee;

  const approveTx = await token.approve(payload.escrowContract, total);
  await approveTx.wait();
  const fundTx = await escrow.createPayment(
    payload.paymentIdBytes32,
    payload.receiver,
    payload.amount,
    payload.fee,
    payload.expiresAt,
    payload.memoHash,
    payload.flow,
    payload.autoRelease
  );
  const receipt = await fundTx.wait();
  return receipt?.hash || fundTx.hash;
}

export async function releasePaymentWithWallet(payment: Payment, config: AppConfig) {
  const payload = requirePayload(payment);
  const signer = await signerFor(config);
  const escrow = new Contract(payload.escrowContract, ESCROW_ABI, signer);
  const tx = await escrow.releasePayment(payload.paymentIdBytes32);
  const receipt = await tx.wait();
  return receipt?.hash || tx.hash;
}

export async function refundPaymentWithWallet(payment: Payment, config: AppConfig) {
  const payload = requirePayload(payment);
  const signer = await signerFor(config);
  const escrow = new Contract(payload.escrowContract, ESCROW_ABI, signer);
  const tx = await escrow.refundExpired(payload.paymentIdBytes32);
  const receipt = await tx.wait();
  return receipt?.hash || tx.hash;
}
