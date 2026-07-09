import type { FlowType, PaymentStatus } from "./types";

export const flowLabels: Record<FlowType, string> = {
  QR: "QR Pay",
  LINK: "Payment Link",
  REMITTANCE: "Remittance"
};

export const localeNames = {
  en: "English",
  ko: "Korean",
  ja: "Japanese",
  vi: "Vietnamese",
  fil: "Filipino"
};

export function statusTone(status: PaymentStatus): "warm" | "good" | "calm" | "bad" {
  if (status === "RELEASED") return "good";
  if (status === "FUNDED") return "calm";
  if (status === "PENDING") return "warm";
  return "bad";
}

export function formatUsdt(value: string | number): string {
  const numeric = typeof value === "number" ? value : Number(value);
  return `${numeric.toLocaleString(undefined, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 6
  })} USDT`;
}

export function shortAddress(address: string): string {
  if (address.length <= 12) return address;
  return `${address.slice(0, 6)}...${address.slice(-4)}`;
}

export function feeIsUnderTarget(percent: string | number): boolean {
  return Number(percent) < 0.5;
}
