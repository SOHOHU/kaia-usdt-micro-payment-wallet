from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.config import Settings
from backend.app.models import (
    Beneficiary,
    CorridorConfig,
    LedgerEntry,
    PaymentFlow,
    PaymentIntent,
    PaymentStatus,
    RiskDecision,
    UsabilityStudy,
    User,
    utc_now,
)
from backend.app.schemas import PaymentCreateRequest, QuoteRequest

USDT_QUANT = Decimal("0.000001")
PCT_QUANT = Decimal("0.0001")


def money(value: Decimal | int | float | str) -> Decimal:
    return Decimal(str(value)).quantize(USDT_QUANT, rounding=ROUND_HALF_UP)


def money_str(value: Decimal | int | float | str) -> str:
    return format(money(value), "f")


def pct_str(value: Decimal | int | float | str) -> str:
    return format(Decimal(str(value)).quantize(PCT_QUANT, rounding=ROUND_HALF_UP), "f")


def public_payment_url(settings: Settings, slug: str | None) -> str | None:
    if not slug:
        return None
    return f"{settings.frontend_base_url.rstrip('/')}/pay/{slug}"


@dataclass(frozen=True)
class RiskResult:
    decision: RiskDecision
    flags: list[str]


class RiskEngine:
    def __init__(self, session: Session, settings: Settings):
        self.session = session
        self.settings = settings

    def evaluate(
        self,
        request: PaymentCreateRequest,
        corridor: CorridorConfig,
        beneficiary: Beneficiary | None,
    ) -> RiskResult:
        flags: list[str] = []
        amount = money(request.amount_usdt)

        if not corridor.enabled:
            flags.append("corridor_disabled")

        if beneficiary is None or not beneficiary.allowlisted:
            flags.append("receiver_not_allowlisted")

        if beneficiary and beneficiary.country != request.destination_country:
            flags.append("beneficiary_country_mismatch")

        if request.flow_type in (PaymentFlow.QR, "QR"):
            max_amount = Decimal(self.settings.max_micro_payment_usdt)
            if amount > max_amount:
                flags.append("above_micro_payment_limit")

        if request.flow_type in (PaymentFlow.REMITTANCE, "REMITTANCE"):
            max_amount = Decimal(self.settings.max_remittance_usdt)
            if amount > max_amount:
                flags.append("above_remittance_limit")

        daily_total = self._released_today(request.sender_user_id)
        if daily_total + amount > Decimal(self.settings.daily_limit_usdt):
            flags.append("daily_limit_would_be_exceeded")

        failed_count = self.session.scalar(
            select(func.count(PaymentIntent.id)).where(
                PaymentIntent.sender_user_id == request.sender_user_id,
                PaymentIntent.status == PaymentStatus.FAILED,
            )
        )
        if failed_count and failed_count >= 3:
            flags.append("repeated_failed_payments")

        blocking = {
            "corridor_disabled",
            "receiver_not_allowlisted",
            "beneficiary_country_mismatch",
            "above_micro_payment_limit",
            "above_remittance_limit",
            "daily_limit_would_be_exceeded",
        }
        if any(flag in blocking for flag in flags):
            return RiskResult(RiskDecision.BLOCKED, flags)
        if flags:
            return RiskResult(RiskDecision.REVIEW, flags)
        return RiskResult(RiskDecision.APPROVED, ["mvp_allowlist_passed"])

    def _released_today(self, user_id: str) -> Decimal:
        since = utc_now() - timedelta(days=1)
        total = self.session.scalar(
            select(func.coalesce(func.sum(PaymentIntent.amount_usdt), 0)).where(
                PaymentIntent.sender_user_id == user_id,
                PaymentIntent.status == PaymentStatus.RELEASED,
                PaymentIntent.released_at >= since,
            )
        )
        return money(total or Decimal("0"))


class ChainGateway:
    def __init__(self, settings: Settings):
        self.settings = settings

    def simulated_hash(self, payment_id: str) -> str:
        digest = hashlib.sha256(
            f"{payment_id}:{utc_now().isoformat()}:{secrets.token_hex(8)}".encode()
        ).hexdigest()
        return f"0x{digest}"

    def escrow_reference(self, payment_id: str) -> str:
        return "0x" + hashlib.sha256(payment_id.encode()).hexdigest()[:64]

    def verify_payment_funding(self, payment: PaymentIntent, tx_hash: str | None) -> bool:
        if self.settings.simulate_chain:
            return True
        return False


class PaymentService:
    def __init__(self, session: Session, settings: Settings):
        self.session = session
        self.settings = settings
        self.risk = RiskEngine(session, settings)
        self.chain = ChainGateway(settings)

    def quote(self, request: QuoteRequest) -> dict:
        corridor = self._get_corridor(request.source_country, request.destination_country)
        amount = money(request.amount_usdt)
        variable_fee = amount * Decimal(corridor.fee_bps) / Decimal("10000")
        flow = PaymentFlow(request.flow_type)
        fixed_fee = Decimal("0") if flow == PaymentFlow.QR else corridor.fixed_fee_usdt
        fee = money(variable_fee + fixed_fee)
        total = money(amount + fee)
        fee_pct = Decimal("0") if amount == 0 else (fee / amount) * Decimal("100")
        local_amount = (amount * corridor.fx_rate).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        return {
            "source_country": corridor.source_country,
            "destination_country": corridor.destination_country,
            "local_currency": corridor.local_currency,
            "amount_usdt": money_str(amount),
            "fee_usdt": money_str(fee),
            "total_usdt": money_str(total),
            "fee_percent": pct_str(fee_pct),
            "fx_rate": format(corridor.fx_rate, "f"),
            "local_amount_estimate": format(local_amount, "f"),
            "eta_seconds": corridor.eta_seconds,
            "success_criterion_met": fee_pct < Decimal("0.5"),
            "corridor_enabled": corridor.enabled,
        }

    def create_payment(self, request: PaymentCreateRequest) -> PaymentIntent:
        sender = self.session.get(User, request.sender_user_id)
        if sender is None:
            raise ValueError("sender_not_found")

        corridor = self._get_corridor(request.source_country, request.destination_country)
        beneficiary = self._resolve_beneficiary(request)
        risk = self.risk.evaluate(request, corridor, beneficiary)
        if risk.decision == RiskDecision.BLOCKED:
            raise PermissionError(",".join(risk.flags))

        quote = self.quote(request)
        payment_id = "pay_" + secrets.token_hex(8)
        slug = "kaia-" + secrets.token_urlsafe(12).replace("_", "").replace("-", "")
        flow = PaymentFlow(request.flow_type)
        receiver = (
            beneficiary.wallet_address
            if beneficiary is not None
            else request.receiver_address
        )
        assert receiver is not None

        qr_payload = {
            "network": "kaia-kairos",
            "chainId": self.settings.kaia_chain_id,
            "token": "USDT",
            "amount": quote["amount_usdt"],
            "receiver": receiver,
            "paymentId": payment_id,
        }

        auto_release = bool(request.auto_release or flow == PaymentFlow.QR)
        payment = PaymentIntent(
            id=payment_id,
            flow_type=flow,
            sender_user_id=request.sender_user_id,
            beneficiary_id=beneficiary.id if beneficiary else None,
            receiver_address=receiver,
            source_country=quote["source_country"],
            destination_country=quote["destination_country"],
            amount_usdt=Decimal(quote["amount_usdt"]),
            fee_usdt=Decimal(quote["fee_usdt"]),
            total_usdt=Decimal(quote["total_usdt"]),
            local_currency=quote["local_currency"],
            fx_rate=Decimal(quote["fx_rate"]),
            local_amount_estimate=Decimal(quote["local_amount_estimate"]),
            eta_seconds=quote["eta_seconds"],
            memo=request.memo,
            payment_slug=slug if flow == PaymentFlow.LINK else None,
            qr_payload=qr_payload,
            auto_release=auto_release,
            risk_decision=risk.decision,
            risk_flags=risk.flags,
            escrow_reference=self.chain.escrow_reference(payment_id),
            expires_at=utc_now() + timedelta(minutes=30),
        )
        self.session.add(payment)
        self._ledger(payment, "intent_created", "system", Decimal("0"), "Payment intent opened")
        self.session.commit()
        self.session.refresh(payment)
        return payment

    def mark_paid(self, payment_id: str, tx_hash: str | None = None) -> PaymentIntent:
        payment = self._get_payment(payment_id)
        if payment.status != PaymentStatus.PENDING:
            raise ValueError("payment_not_pending")

        now = utc_now()
        if now > payment.expires_at:
            payment.status = PaymentStatus.EXPIRED
            self.session.commit()
            raise ValueError("payment_expired")

        if not self.chain.verify_payment_funding(payment, tx_hash):
            raise NotImplementedError("chain_event_verification_required")

        payment.status = PaymentStatus.FUNDED
        payment.paid_at = now
        payment.tx_hash = tx_hash or self.chain.simulated_hash(payment.id)
        self._ledger(payment, "sender_debit", "sender_wallet", -payment.total_usdt, "USDT reserved")
        self._ledger(payment, "escrow_credit", "escrow", payment.amount_usdt, "Escrow funded")
        self._ledger(payment, "fee_accrual", "fee_treasury", payment.fee_usdt, "Fee accrued")

        if payment.auto_release:
            self._release(payment)

        self.session.commit()
        self.session.refresh(payment)
        return payment

    def release(self, payment_id: str) -> PaymentIntent:
        payment = self._get_payment(payment_id)
        if payment.status != PaymentStatus.FUNDED:
            raise ValueError("payment_not_funded")
        if utc_now() >= payment.expires_at:
            payment.status = PaymentStatus.EXPIRED
            self.session.commit()
            raise ValueError("payment_expired")
        if not self.settings.simulate_chain:
            raise NotImplementedError("contract_relayer_required")
        self._release(payment)
        self.session.commit()
        self.session.refresh(payment)
        return payment

    def refund(self, payment_id: str) -> PaymentIntent:
        payment = self._get_payment(payment_id)
        if payment.status != PaymentStatus.FUNDED:
            raise ValueError("payment_not_refundable")
        payment.status = PaymentStatus.REFUNDED
        self._ledger(payment, "refund", "sender_wallet", payment.total_usdt, "Payment refunded")
        self.session.commit()
        self.session.refresh(payment)
        return payment

    def serialize_payment(self, payment: PaymentIntent) -> dict:
        return {
            "id": payment.id,
            "flow_type": payment.flow_type.value,
            "status": payment.status.value,
            "sender_user_id": payment.sender_user_id,
            "beneficiary_id": payment.beneficiary_id,
            "receiver_address": payment.receiver_address,
            "source_country": payment.source_country,
            "destination_country": payment.destination_country,
            "amount_usdt": money_str(payment.amount_usdt),
            "fee_usdt": money_str(payment.fee_usdt),
            "total_usdt": money_str(payment.total_usdt),
            "local_currency": payment.local_currency,
            "fx_rate": format(payment.fx_rate, "f"),
            "local_amount_estimate": format(payment.local_amount_estimate, "f"),
            "eta_seconds": payment.eta_seconds,
            "memo": payment.memo,
            "payment_url": public_payment_url(self.settings, payment.payment_slug),
            "payment_slug": payment.payment_slug,
            "qr_payload": payment.qr_payload,
            "auto_release": payment.auto_release,
            "risk_decision": payment.risk_decision.value,
            "risk_flags": payment.risk_flags,
            "escrow_reference": payment.escrow_reference,
            "tx_hash": payment.tx_hash,
            "created_at": payment.created_at.isoformat(),
            "paid_at": payment.paid_at.isoformat() if payment.paid_at else None,
            "released_at": payment.released_at.isoformat() if payment.released_at else None,
            "expires_at": payment.expires_at.isoformat(),
        }

    def metrics(self) -> dict:
        payments = self.session.scalars(select(PaymentIntent)).all()
        released = [p for p in payments if p.status == PaymentStatus.RELEASED]
        total_volume = sum((p.amount_usdt for p in released), Decimal("0"))
        total_fee = sum((p.fee_usdt for p in released), Decimal("0"))
        avg_fee_pct = Decimal("0")
        if total_volume > 0:
            avg_fee_pct = (total_fee / total_volume) * Decimal("100")
        counts_by_status = {status.value: 0 for status in PaymentStatus}
        counts_by_flow = {flow.value: {"total": 0, "released": 0} for flow in PaymentFlow}
        for p in payments:
            counts_by_status[p.status.value] += 1
            counts_by_flow[p.flow_type.value]["total"] += 1
            if p.status == PaymentStatus.RELEASED:
                counts_by_flow[p.flow_type.value]["released"] += 1
        success_rate = Decimal("0")
        if payments:
            success_rate = Decimal(len(released)) / Decimal(len(payments)) * Decimal("100")
        usability_total = self.session.scalar(select(func.count(UsabilityStudy.id))) or 0
        usability_completed = (
            self.session.scalar(
                select(func.count(UsabilityStudy.id)).where(
                    UsabilityStudy.completed_core_flow.is_(True)
                )
            )
            or 0
        )
        average_eta = 0
        if payments:
            average_eta = round(sum(p.eta_seconds for p in payments) / len(payments), 2)
        return {
            "total_volume_usdt": money_str(total_volume),
            "total_fee_usdt": money_str(total_fee),
            "average_fee_percent": pct_str(avg_fee_pct),
            "success_rate_percent": pct_str(success_rate),
            "payments_by_status": counts_by_status,
            "flows": {
                flow: {
                    **stats,
                    "success_rate_percent": pct_str(
                        Decimal(stats["released"]) / Decimal(stats["total"]) * Decimal("100")
                        if stats["total"]
                        else Decimal("0")
                    ),
                }
                for flow, stats in counts_by_flow.items()
            },
            "average_eta_seconds": average_eta,
            "usability_study": {
                "target_users": 10,
                "completed_users": usability_completed,
                "total_users": usability_total,
                "target_met": usability_completed >= 10,
            },
            "success_criterion_met": avg_fee_pct < Decimal("0.5") if released else True,
        }

    def _release(self, payment: PaymentIntent) -> None:
        payment.status = PaymentStatus.RELEASED
        payment.released_at = utc_now()
        self._ledger(
            payment,
            "receiver_credit",
            payment.receiver_address,
            payment.amount_usdt,
            "USDT released to receiver",
        )
        self._ledger(
            payment,
            "escrow_debit",
            "escrow",
            -payment.amount_usdt,
            "Escrow cleared",
        )

    def _get_corridor(self, source_country: str, destination_country: str) -> CorridorConfig:
        corridor = self.session.scalar(
            select(CorridorConfig).where(
                CorridorConfig.source_country == source_country.upper(),
                CorridorConfig.destination_country == destination_country.upper(),
            )
        )
        if corridor is None:
            raise LookupError("corridor_not_supported")
        return corridor

    def _resolve_beneficiary(self, request: PaymentCreateRequest) -> Beneficiary | None:
        if request.beneficiary_id:
            beneficiary = self.session.get(Beneficiary, request.beneficiary_id)
            if beneficiary is not None and beneficiary.user_id != request.sender_user_id:
                raise PermissionError("beneficiary_not_owned")
            return beneficiary
        if request.receiver_address:
            return self.session.scalar(
                select(Beneficiary).where(
                    Beneficiary.user_id == request.sender_user_id,
                    Beneficiary.wallet_address == request.receiver_address,
                )
            )
        return None

    def _get_payment(self, payment_id: str) -> PaymentIntent:
        payment = self.session.get(PaymentIntent, payment_id)
        if payment is None:
            raise LookupError("payment_not_found")
        return payment

    def _ledger(
        self,
        payment: PaymentIntent,
        entry_type: str,
        account: str,
        amount: Decimal,
        description: str,
    ) -> None:
        self.session.add(
            LedgerEntry(
                payment_id=payment.id,
                entry_type=entry_type,
                account=account,
                amount_usdt=money(amount),
                description=description,
            )
        )
