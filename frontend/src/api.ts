import type { AppConfig, Beneficiary, Corridor, DemoUser, FlowType, Metrics, Payment, Quote } from "./types";

const API_BASE = import.meta.env.VITE_API_BASE_URL || "";
const API_KEY = import.meta.env.VITE_API_KEY || "";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...(API_KEY ? { "X-API-Key": API_KEY } : {}),
      ...(init?.headers || {})
    },
    ...init
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = body?.detail ? JSON.stringify(body.detail) : response.statusText;
    throw new Error(detail);
  }
  return body as T;
}

export const api = {
  config: () => request<AppConfig>("/api/config"),
  demoUser: () => request<DemoUser>("/api/users/demo"),
  beneficiaries: () => request<Beneficiary[]>("/api/beneficiaries"),
  corridors: () => request<Corridor[]>("/api/corridors"),
  metrics: () => request<Metrics>("/api/metrics"),
  payments: () => request<Payment[]>("/api/payments"),
  paymentBySlug: (slug: string) => request<Payment>(`/api/payments/by-slug/${slug}`),
  quote: (input: {
    source_country: string;
    destination_country: string;
    amount_usdt: string;
    flow_type: FlowType;
  }) =>
    request<Quote>("/api/remittance/quote", {
      method: "POST",
      body: JSON.stringify(input)
    }),
  createPayment: (input: {
    sender_user_id: string;
    source_country: string;
    destination_country: string;
    amount_usdt: string;
    flow_type: FlowType;
    beneficiary_id?: string;
    memo?: string;
    auto_release?: boolean;
  }) =>
    request<Payment>("/api/payments", {
      method: "POST",
      body: JSON.stringify(input)
    }),
  payPayment: (id: string, txHash?: string) =>
    request<Payment>(`/api/payments/${id}/pay`, {
      method: "POST",
      body: JSON.stringify({ tx_hash: txHash })
    }),
  releasePayment: (id: string, txHash?: string) =>
    request<Payment>(`/api/payments/${id}/release`, {
      method: "POST",
      body: JSON.stringify({ tx_hash: txHash })
    }),
  refundPayment: (id: string, txHash?: string) =>
    request<Payment>(`/api/payments/${id}/refund`, {
      method: "POST",
      body: JSON.stringify({ tx_hash: txHash })
    })
};
