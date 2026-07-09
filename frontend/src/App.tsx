import { useEffect, useMemo, useState, type CSSProperties } from "react";
import {
  ArrowRight,
  BarChart3,
  CheckCircle2,
  Clock3,
  Copy,
  Link2,
  QrCode,
  RefreshCw,
  ShieldCheck,
  Smartphone,
  Wallet
} from "lucide-react";
import { QRCodeSVG } from "qrcode.react";
import { api } from "./api";
import { feeIsUnderTarget, flowLabels, formatUsdt, localeNames, shortAddress, statusTone } from "./product";
import type { AppConfig, Beneficiary, Corridor, DemoUser, FlowType, Metrics, Payment, Quote } from "./types";
import {
  connectWallet,
  fundPaymentWithWallet,
  refundPaymentWithWallet,
  releasePaymentWithWallet
} from "./wallet";

const defaultMetrics: Metrics = {
  total_volume_usdt: "0",
  total_fee_usdt: "0",
  average_fee_percent: "0",
  success_rate_percent: "0",
  payments_by_status: {
    PENDING: 0,
    FUNDED: 0,
    RELEASED: 0,
    REFUNDED: 0,
    EXPIRED: 0,
    FAILED: 0
  },
  flows: {
    QR: { total: 0, released: 0, success_rate_percent: "0" },
    LINK: { total: 0, released: 0, success_rate_percent: "0" },
    REMITTANCE: { total: 0, released: 0, success_rate_percent: "0" }
  },
  average_eta_seconds: 0,
  usability_study: {
    target_users: 10,
    completed_users: 0,
    total_users: 0,
    target_met: false
  },
  success_criterion_met: true
};

function App() {
  const [flow, setFlow] = useState<FlowType>("REMITTANCE");
  const [amount, setAmount] = useState("25.00");
  const [memo, setMemo] = useState("Family support");
  const [locale, setLocale] = useState<keyof typeof localeNames>("en");
  const [config, setConfig] = useState<AppConfig | null>(null);
  const [user, setUser] = useState<DemoUser | null>(null);
  const [beneficiaries, setBeneficiaries] = useState<Beneficiary[]>([]);
  const [corridors, setCorridors] = useState<Corridor[]>([]);
  const [beneficiaryId, setBeneficiaryId] = useState("ben-ph-maria");
  const [quote, setQuote] = useState<Quote | null>(null);
  const [payments, setPayments] = useState<Payment[]>([]);
  const [activePayment, setActivePayment] = useState<Payment | null>(null);
  const [metrics, setMetrics] = useState<Metrics>(defaultMetrics);
  const [connectedWallet, setConnectedWallet] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const beneficiary = useMemo(
    () => beneficiaries.find((item) => item.id === beneficiaryId) || beneficiaries[0],
    [beneficiaries, beneficiaryId]
  );
  const destination = beneficiary?.country || "PH";
  const corridor = corridors.find((item) => item.destination_country === destination);

  async function load() {
    const slugMatch = window.location.pathname.match(/^\/pay\/([^/]+)$/);
    const [loadedConfig, loadedUser, loadedBeneficiaries, loadedCorridors, loadedPayments, loadedMetrics] =
      await Promise.all([
        api.config(),
        api.demoUser(),
        api.beneficiaries(),
        api.corridors(),
        api.payments(),
        api.metrics()
      ]);
    setConfig(loadedConfig);
    setUser(loadedUser);
    setBeneficiaries(loadedBeneficiaries);
    setCorridors(loadedCorridors);
    setPayments(loadedPayments);
    setMetrics(loadedMetrics);
    if (!loadedBeneficiaries.some((item) => item.id === beneficiaryId)) {
      setBeneficiaryId(loadedBeneficiaries[0]?.id || "");
    }
    if (slugMatch) {
      const linkedPayment = await api.paymentBySlug(slugMatch[1]);
      setActivePayment(linkedPayment);
    } else {
      setActivePayment(loadedPayments[0] || null);
    }
  }

  useEffect(() => {
    load().catch((err) => setError(err.message));
  }, []);

  useEffect(() => {
    if (!beneficiary || Number(amount) <= 0) return;
    const handle = window.setTimeout(() => {
      api
        .quote({
          source_country: "KR",
          destination_country: beneficiary.country,
          amount_usdt: amount,
          flow_type: flow
        })
        .then(setQuote)
        .catch((err) => setError(err.message));
    }, 180);
    return () => window.clearTimeout(handle);
  }, [amount, beneficiary, flow]);

  async function runAction(action: () => Promise<Payment>) {
    setBusy(true);
    setError("");
    try {
      const payment = await action();
      setActivePayment(payment);
      await load();
      setActivePayment(payment);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unexpected error");
    } finally {
      setBusy(false);
    }
  }

  function createPayment() {
    if (!user || !beneficiary) return;
    runAction(() =>
      api.createPayment({
        sender_user_id: user.id,
        source_country: "KR",
        destination_country: beneficiary.country,
        amount_usdt: amount,
        flow_type: flow,
        beneficiary_id: beneficiary.id,
        memo,
        auto_release: flow === "QR"
      })
    );
  }

  async function connectActiveWallet() {
    if (!config) return;
    setBusy(true);
    setError("");
    try {
      const address = await connectWallet(config);
      setConnectedWallet(address);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unexpected error");
    } finally {
      setBusy(false);
    }
  }

  function payActivePayment() {
    if (!activePayment) return;
    runAction(async () => {
      const txHash = config && !config.simulate_chain
        ? await fundPaymentWithWallet(activePayment, config)
        : undefined;
      return api.payPayment(activePayment.id, txHash);
    });
  }

  function releaseActivePayment() {
    if (!activePayment) return;
    runAction(async () => {
      const txHash = config && !config.simulate_chain
        ? await releasePaymentWithWallet(activePayment, config)
        : undefined;
      return api.releasePayment(activePayment.id, txHash);
    });
  }

  function refundActivePayment() {
    if (!activePayment) return;
    runAction(async () => {
      const txHash = config && !config.simulate_chain
        ? await refundPaymentWithWallet(activePayment, config)
        : undefined;
      return api.refundPayment(activePayment.id, txHash);
    });
  }

  const qrValue = activePayment?.qr_payload
    ? JSON.stringify(activePayment.qr_payload)
    : activePayment?.payment_url || "kaia-usdt-wallet";
  const settlementState = activePayment?.status === "RELEASED"
    ? "released"
    : activePayment?.status === "FUNDED"
      ? "funded"
      : "pending";
  const studyProgress = Math.min(
    100,
    Math.round((metrics.usability_study.completed_users / metrics.usability_study.target_users) * 100)
  );

  return (
    <main className="app-shell" aria-busy={busy}>
      <header className="topbar">
        <div className="brand-lockup">
          <div className="brand-mark">K</div>
          <div>
            <p className="eyebrow">Kaia Kairos</p>
            <h1>USDT Micro-Payment Wallet</h1>
          </div>
        </div>
        <div className="top-actions">
          <select value={locale} onChange={(event) => setLocale(event.target.value as keyof typeof localeNames)}>
            {Object.entries(localeNames).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
          <button className="wallet-button" onClick={connectActiveWallet} disabled={busy || !config}>
            <Wallet size={17} />
            {connectedWallet ? shortAddress(connectedWallet) : "Connect"}
          </button>
          <button className="icon-button" onClick={() => load()} aria-label="Refresh">
            <RefreshCw size={18} />
          </button>
        </div>
      </header>

      <section className="wallet-strip">
        <div>
          <span className="label">Wallet Balance</span>
          <strong>{formatUsdt(user?.balance_usdt || "0")}</strong>
        </div>
        <div>
          <span className="label">Smart Account</span>
          <strong>{shortAddress(user?.wallet_address || "0x0000000000000000000000000000000000000000")}</strong>
        </div>
        <div>
          <span className="label">Gas</span>
          <strong>Sponsored</strong>
        </div>
        <div>
          <span className="label">Receivers</span>
          <strong>{beneficiaries.filter((item) => item.allowlisted).length} allowed</strong>
        </div>
      </section>

      {error && <div className="error-banner">{error}</div>}

      <section className="work-grid">
        <div className="panel send-panel">
          <div className="panel-heading">
            <div>
              <p className="eyebrow">Send</p>
              <h2>Pay or remit USDT</h2>
            </div>
            <Smartphone size={22} />
          </div>

          <div className="segments">
            {(["QR", "LINK", "REMITTANCE"] as FlowType[]).map((item) => (
              <button
                key={item}
                className={flow === item ? "active" : ""}
                onClick={() => setFlow(item)}
                aria-pressed={flow === item}
                type="button"
              >
                {item === "QR" && <QrCode size={16} />}
                {item === "LINK" && <Link2 size={16} />}
                {item === "REMITTANCE" && <ArrowRight size={16} />}
                {flowLabels[item]}
              </button>
            ))}
          </div>

          <div className="form-grid">
            <label>
              Receiver
              <select value={beneficiaryId} onChange={(event) => setBeneficiaryId(event.target.value)}>
                {beneficiaries.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.display_name} · {item.country}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Amount
              <input value={amount} onChange={(event) => setAmount(event.target.value)} inputMode="decimal" />
            </label>
            <label className="wide">
              Memo
              <input value={memo} onChange={(event) => setMemo(event.target.value)} />
            </label>
          </div>

          <div className="quote-grid">
            <Metric label="Receiver gets" value={`${quote?.local_amount_estimate || "0.00"} ${quote?.local_currency || ""}`} />
            <Metric label="Network + service" value={formatUsdt(quote?.fee_usdt || "0")} good={quote ? feeIsUnderTarget(quote.fee_percent) : true} />
            <Metric label="Total debit" value={formatUsdt(quote?.total_usdt || amount)} />
            <Metric label="ETA" value={`${quote?.eta_seconds || corridor?.eta_seconds || 0}s`} />
          </div>

          <div className="risk-line">
            <ShieldCheck size={18} />
            <span>{beneficiary?.allowlisted ? "Allowlist passed" : "Receiver review needed"}</span>
            <span className={quote?.success_criterion_met ? "pill good" : "pill bad"}>
              {quote?.fee_percent || "0.0000"}% cost
            </span>
          </div>

          <button className="primary-action" onClick={createPayment} disabled={busy || !beneficiary}>
            <Wallet size={18} />
            Create {flowLabels[flow]}
          </button>
        </div>

        <div className="panel checkout-panel">
          <div className="panel-heading">
            <div>
              <p className="eyebrow">Checkout</p>
              <h2>{activePayment ? activePayment.id : "No payment yet"}</h2>
            </div>
            {activePayment && <span className={`status ${statusTone(activePayment.status)}`}>{activePayment.status}</span>}
          </div>

          <div className="qr-box">
            <QRCodeSVG value={qrValue} size={164} fgColor="#173225" bgColor="#ffffff" level="M" />
          </div>

          <div className={`settlement-rail ${settlementState}`} aria-hidden="true">
            <span className="rail-node sender" />
            <span className="rail-line" />
            <span className="rail-node escrow" />
            <span className="rail-line" />
            <span className="rail-node receiver" />
          </div>

          <div className="payment-summary">
            <div>
              <span className="label">Amount</span>
              <strong>{formatUsdt(activePayment?.amount_usdt || "0")}</strong>
            </div>
            <div>
              <span className="label">Escrow</span>
              <strong>{shortAddress(config?.escrow_contract_address || activePayment?.escrow_reference || "0x0000000000000000000000000000000000000000")}</strong>
            </div>
            <div>
              <span className="label">Destination</span>
              <strong>{activePayment?.destination_country || destination}</strong>
            </div>
            <div>
              <span className="label">Risk</span>
              <strong>{activePayment?.risk_decision || "APPROVED"}</strong>
            </div>
          </div>

          {activePayment?.payment_url && (
            <div className="link-chip">
              <Link2 size={16} />
              <span>{activePayment.payment_url}</span>
              <Copy size={15} />
            </div>
          )}

          <div className="checkout-actions">
            <button disabled={!activePayment || busy || activePayment.status !== "PENDING"} onClick={payActivePayment}>
              <CheckCircle2 size={17} />
              Pay
            </button>
            <button disabled={!activePayment || busy || activePayment.status !== "FUNDED"} onClick={releaseActivePayment}>
              <ArrowRight size={17} />
              Release
            </button>
            <button disabled={!activePayment || busy || activePayment.status !== "FUNDED"} onClick={refundActivePayment}>
              <RefreshCw size={17} />
              Refund
            </button>
          </div>
        </div>
      </section>

      <section className="ops-grid">
        <div className="panel metrics-panel">
          <div className="panel-heading">
            <div>
              <p className="eyebrow">Metrics</p>
              <h2>Cost, time, success</h2>
            </div>
            <BarChart3 size={22} />
          </div>
          <div className="metric-row">
            <Metric label="Volume" value={formatUsdt(metrics.total_volume_usdt)} />
            <Metric label="Avg cost" value={`${metrics.average_fee_percent}%`} good={metrics.success_criterion_met} />
            <Metric label="Success" value={`${metrics.success_rate_percent}%`} />
            <Metric label="Avg time" value={`${metrics.average_eta_seconds}s`} />
          </div>
          <div className="flow-bars">
            {(["QR", "LINK", "REMITTANCE"] as FlowType[]).map((item) => (
              <div key={item}>
                <div className="flow-label">
                  <span>{flowLabels[item]}</span>
                  <strong>{metrics.flows[item].success_rate_percent}%</strong>
                </div>
                <div className="bar-track">
                  <div style={{ width: `${Math.min(Number(metrics.flows[item].success_rate_percent), 100)}%` }} />
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="panel study-panel">
          <div className="panel-heading">
            <div>
              <p className="eyebrow">Usability</p>
              <h2>{metrics.usability_study.completed_users}/{metrics.usability_study.target_users} completed</h2>
            </div>
            <ShieldCheck size={22} />
          </div>
          <div
            className="study-ring"
            style={{ "--study-progress": `${studyProgress}%` } as CSSProperties}
          >
            <span>{metrics.usability_study.target_met ? "Ready" : "In study"}</span>
          </div>
          <p className="quiet-copy">
            KR, JP, VN, PH language coverage is tracked with completed demo users and flow completion time.
          </p>
        </div>
      </section>

      <section className="panel activity-panel">
        <div className="panel-heading">
          <div>
            <p className="eyebrow">Activity</p>
            <h2>Recent transfers</h2>
          </div>
          <Clock3 size={22} />
        </div>
        <div className="activity-list">
          {payments.length === 0 && <div className="empty-state">No transfers yet</div>}
          {payments.map((payment) => (
            <button key={payment.id} className="activity-item" onClick={() => setActivePayment(payment)}>
              <div>
                <strong>{flowLabels[payment.flow_type]}</strong>
                <span>{payment.destination_country} · {formatUsdt(payment.amount_usdt)}</span>
              </div>
              <span className={`status ${statusTone(payment.status)}`}>{payment.status}</span>
            </button>
          ))}
        </div>
      </section>
    </main>
  );
}

function Metric({ label, value, good }: { label: string; value: string; good?: boolean }) {
  return (
    <div className="metric">
      <span className="label">{label}</span>
      <strong className={good === undefined ? "" : good ? "good-text" : "bad-text"}>{value}</strong>
    </div>
  );
}

export default App;
