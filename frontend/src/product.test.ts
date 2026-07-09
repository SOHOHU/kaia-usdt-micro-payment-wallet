import { describe, expect, it } from "vitest";
import { feeIsUnderTarget, formatUsdt, shortAddress, statusTone } from "./product";

describe("product helpers", () => {
  it("formats USDT amounts without losing small payment precision", () => {
    expect(formatUsdt("0.750000")).toBe("0.75 USDT");
    expect(formatUsdt("1250.123456")).toBe("1,250.123456 USDT");
  });

  it("marks the project cost target at under 0.5 percent", () => {
    expect(feeIsUnderTarget("0.3500")).toBe(true);
    expect(feeIsUnderTarget("0.5000")).toBe(false);
  });

  it("maps payment statuses to stable visual tones", () => {
    expect(statusTone("RELEASED")).toBe("good");
    expect(statusTone("FUNDED")).toBe("calm");
    expect(statusTone("PENDING")).toBe("warm");
    expect(statusTone("REFUNDED")).toBe("bad");
  });

  it("shortens wallet addresses", () => {
    expect(shortAddress("0x1234567890abcdef")).toBe("0x1234...cdef");
  });
});

