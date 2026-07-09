export type FlowType = "QR" | "LINK" | "REMITTANCE";
export type PaymentStatus = "PENDING" | "FUNDED" | "RELEASED" | "REFUNDED" | "EXPIRED" | "FAILED";

export interface DemoUser {
  id: string;
  display_name: string;
  locale: string;
  country: string;
  wallet_address: string;
  balance_usdt: string;
}

export interface Beneficiary {
  id: string;
  display_name: string;
  country: string;
  wallet_address: string;
  relationship: string;
  allowlisted: boolean;
}

export interface Corridor {
  source_country: string;
  destination_country: string;
  local_currency: string;
  fx_rate: string;
  fee_bps: number;
  fixed_fee_usdt: string;
  eta_seconds: number;
  enabled: boolean;
}

export interface Quote {
  source_country: string;
  destination_country: string;
  local_currency: string;
  amount_usdt: string;
  fee_usdt: string;
  total_usdt: string;
  fee_percent: string;
  fx_rate: string;
  local_amount_estimate: string;
  eta_seconds: number;
  success_criterion_met: boolean;
  corridor_enabled: boolean;
}

export interface Payment {
  id: string;
  flow_type: FlowType;
  status: PaymentStatus;
  sender_user_id: string;
  beneficiary_id: string | null;
  receiver_address: string;
  source_country: string;
  destination_country: string;
  amount_usdt: string;
  fee_usdt: string;
  total_usdt: string;
  local_currency: string;
  fx_rate: string;
  local_amount_estimate: string;
  eta_seconds: number;
  memo: string;
  payment_url: string | null;
  payment_slug: string | null;
  qr_payload: Record<string, unknown> | null;
  auto_release: boolean;
  risk_decision: "APPROVED" | "REVIEW" | "BLOCKED";
  risk_flags: string[];
  escrow_reference: string | null;
  tx_hash: string | null;
  release_tx_hash: string | null;
  refund_tx_hash: string | null;
  created_at: string;
  paid_at: string | null;
  released_at: string | null;
  expires_at: string;
}

export interface AppConfig {
  app_name: string;
  kaia_chain_id: number;
  kaia_rpc_url: string;
  usdt_contract_address: string;
  escrow_contract_address: string;
  simulate_chain: boolean;
  supported_locales: string[];
}

export interface Metrics {
  total_volume_usdt: string;
  total_fee_usdt: string;
  average_fee_percent: string;
  success_rate_percent: string;
  payments_by_status: Record<PaymentStatus, number>;
  flows: Record<FlowType, { total: number; released: number; success_rate_percent: string }>;
  average_eta_seconds: number;
  usability_study: {
    target_users: number;
    completed_users: number;
    total_users: number;
    target_met: boolean;
  };
  success_criterion_met: boolean;
}
