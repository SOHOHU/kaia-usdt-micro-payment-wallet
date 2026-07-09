from __future__ import annotations

import hashlib
import json
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from urllib.request import Request, urlopen

from eth_utils import keccak
from sqlalchemy import or_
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
USDT_DECIMALS = Decimal("1000000")
ZERO_ADDRESS = "0x0000000000000000000000000000000000000000"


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


def usdt_units(value: Decimal | int | float | str) -> int:
    return int((money(value) * USDT_DECIMALS).to_integral_value())


def topic_address(address: str) -> str:
    return "0x" + address.lower().removeprefix("0x").rjust(64, "0")


def event_topic(signature: str) -> str:
    return "0x" + keccak(text=signature).hex()


PAYMENT_FUNDED_TOPIC = event_topic(
    "PaymentFunded(bytes32,address,address,uint256,uint256,uint8)"
)
PAYMENT_RELEASED_TOPIC = event_topic(
    "PaymentReleased(bytes32,address,uint256,uint256)"
)
PAYMENT_REFUNDED_TOPIC = event_topic(
    "PaymentRefunded(bytes32,address,uint256)"
)

FLOW_VALUES = {
    PaymentFlow.QR: 0,
    PaymentFlow.LINK: 1,
    PaymentFlow.REMITTANCE: 2,
}


def memo_hash(memo: str | None) -> str:
    return "0x" + keccak(text=memo or "").hex()


def expires_at_unix(expires_at: datetime) -> int:
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    return int(expires_at.timestamp())


@dataclass(frozen=True)
class EscrowPaymentState:
    payer: str
    receiver: str
    amount: int
    fee: int
    expires_at: int
    memo_hash: str
    flow: int
    status: int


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
        receipt = self._receipt_or_raise(tx_hash)
        if not self._has_payment_funded(receipt, payment):
            return False
        if payment.auto_release and not self._has_payment_released(receipt, payment):
            return False
        return self._payment_state_matches(payment, allowed_statuses={1, 2})

    def verify_payment_release(self, payment: PaymentIntent, tx_hash: str | None) -> bool:
        if self.settings.simulate_chain:
            return True
        receipt = self._receipt_or_raise(tx_hash)
        return self._has_payment_released(receipt, payment) and self._payment_state_matches(
            payment, allowed_statuses={2}
        )

    def verify_payment_refund(self, payment: PaymentIntent, tx_hash: str | None) -> bool:
        if self.settings.simulate_chain:
            return True
        receipt = self._receipt_or_raise(tx_hash)
        return self._has_payment_refunded(receipt, payment) and self._payment_state_matches(
            payment, allowed_statuses={3}
        )

    def _receipt_or_raise(self, tx_hash: str | None) -> dict:
        if not tx_hash:
            raise ValueError("tx_hash_required")
        if self.settings.escrow_contract_address.lower() == ZERO_ADDRESS:
            raise ValueError("escrow_contract_not_configured")
        receipt = self._rpc("eth_getTransactionReceipt", [tx_hash])
        if not receipt:
            raise ValueError("tx_not_found")
        if int(str(receipt.get("status", "0x0")), 16) != 1:
            raise ValueError("tx_failed")
        return receipt

    def _rpc(self, method: str, params: list) -> dict | None:
        payload = json.dumps(
            {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        ).encode()
        request = Request(
            self.settings.kaia_rpc_url,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(request, timeout=20) as response:
            body = json.loads(response.read().decode())
        if body.get("error"):
            raise ValueError(f"rpc_error:{body['error'].get('message', 'unknown')}")
        return body.get("result")

    def _has_payment_funded(self, receipt: dict, payment: PaymentIntent) -> bool:
        payment_topic = (payment.escrow_reference or "").lower()
        payer_topic = topic_address(self._expected_payer_address(payment))
        receiver_topic = topic_address(payment.receiver_address)
        amount = usdt_units(payment.amount_usdt)
        fee = usdt_units(payment.fee_usdt)
        flow_value = FLOW_VALUES[payment.flow_type]
        for log in receipt.get("logs", []):
            if log.get("address", "").lower() != self.settings.escrow_contract_address.lower():
                continue
            topics = [topic.lower() for topic in log.get("topics", [])]
            if len(topics) < 4:
                continue
            if topics[0] != PAYMENT_FUNDED_TOPIC.lower():
                continue
            if topics[1] != payment_topic:
                continue
            if topics[2] != payer_topic:
                continue
            if topics[3] != receiver_topic:
                continue
            data_values = self._decode_uints(log.get("data", "0x"), 3)
            if data_values == [amount, fee, flow_value]:
                return True
        return False

    def _has_payment_released(self, receipt: dict, payment: PaymentIntent) -> bool:
        payment_topic = (payment.escrow_reference or "").lower()
        receiver_topic = topic_address(payment.receiver_address)
        amount = usdt_units(payment.amount_usdt)
        fee = usdt_units(payment.fee_usdt)
        for log in receipt.get("logs", []):
            if log.get("address", "").lower() != self.settings.escrow_contract_address.lower():
                continue
            topics = [topic.lower() for topic in log.get("topics", [])]
            if len(topics) < 3:
                continue
            if topics[0] != PAYMENT_RELEASED_TOPIC.lower():
                continue
            if topics[1] != payment_topic:
                continue
            if topics[2] != receiver_topic:
                continue
            data_values = self._decode_uints(log.get("data", "0x"), 2)
            if data_values == [amount, fee]:
                return True
        return False

    def _has_payment_refunded(self, receipt: dict, payment: PaymentIntent) -> bool:
        payment_topic = (payment.escrow_reference or "").lower()
        payer_topic = topic_address(self._expected_payer_address(payment))
        total_refund = usdt_units(payment.total_usdt)
        for log in receipt.get("logs", []):
            if log.get("address", "").lower() != self.settings.escrow_contract_address.lower():
                continue
            topics = [topic.lower() for topic in log.get("topics", [])]
            if len(topics) < 3:
                continue
            if topics[0] != PAYMENT_REFUNDED_TOPIC.lower():
                continue
            if topics[1] != payment_topic:
                continue
            if topics[2] != payer_topic:
                continue
            data_values = self._decode_uints(log.get("data", "0x"), 1)
            if data_values == [total_refund]:
                return True
        return False

    def _payment_state_matches(self, payment: PaymentIntent, allowed_statuses: set[int]) -> bool:
        state = self._fetch_payment_state(payment)
        expected_payer = self._expected_payer_address(payment).lower()
        return (
            state.payer.lower() == expected_payer
            and state.receiver.lower() == payment.receiver_address.lower()
            and state.amount == usdt_units(payment.amount_usdt)
            and state.fee == usdt_units(payment.fee_usdt)
            and state.expires_at == expires_at_unix(payment.expires_at)
            and state.memo_hash.lower() == memo_hash(payment.memo).lower()
            and state.flow == FLOW_VALUES[payment.flow_type]
            and state.status in allowed_statuses
        )

    def _fetch_payment_state(self, payment: PaymentIntent) -> EscrowPaymentState:
        if not payment.escrow_reference:
            raise ValueError("payment_id_bytes32_missing")
        selector = keccak(text="payments(bytes32)")[:4].hex()
        payment_id = payment.escrow_reference.lower().removeprefix("0x").rjust(64, "0")
        result = self._rpc(
            "eth_call",
            [{"to": self.settings.escrow_contract_address, "data": f"0x{selector}{payment_id}"}, "latest"],
        )
        if not result or result == "0x":
            raise ValueError("payment_state_not_found")
        words = self._decode_words(result, 8)
        return EscrowPaymentState(
            payer="0x" + words[0][-40:],
            receiver="0x" + words[1][-40:],
            amount=int(words[2], 16),
            fee=int(words[3], 16),
            expires_at=int(words[4], 16),
            memo_hash="0x" + words[5],
            flow=int(words[6], 16),
            status=int(words[7], 16),
        )

    def _expected_payer_address(self, payment: PaymentIntent) -> str:
        if payment.sender and payment.sender.wallet_address:
            return payment.sender.wallet_address
        raise ValueError("sender_wallet_not_configured")

    def _decode_uints(self, data: str, count: int) -> list[int]:
        raw = data.removeprefix("0x")
        if len(raw) < 64 * count:
            return []
        return [int(raw[i * 64 : (i + 1) * 64], 16) for i in range(count)]

    def _decode_words(self, data: str, count: int) -> list[str]:
        raw = data.removeprefix("0x")
        if len(raw) < 64 * count:
            raise ValueError("bad_contract_state")
        return [raw[i * 64 : (i + 1) * 64] for i in range(count)]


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

        auto_release = bool(request.auto_release or flow == PaymentFlow.QR)
        expires_at = utc_now() + timedelta(minutes=30)
        escrow_reference = self.chain.escrow_reference(payment_id)
        qr_payload = {
            "network": "kaia-kairos",
            "chainId": self.settings.kaia_chain_id,
            "token": "USDT",
            "tokenContract": self.settings.usdt_contract_address,
            "escrowContract": self.settings.escrow_contract_address,
            "amount": quote["amount_usdt"],
            "fee": quote["fee_usdt"],
            "receiver": receiver,
            "paymentId": payment_id,
            "paymentIdBytes32": escrow_reference,
            "expiresAt": expires_at.isoformat(),
            "expiresAtUnix": expires_at_unix(expires_at),
            "memoHash": memo_hash(request.memo),
            "flow": FLOW_VALUES[flow],
            "autoRelease": auto_release,
            "contractMethod": "createPayment(bytes32,address,uint256,uint256,uint64,bytes32,uint8,bool)",
        }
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
            escrow_reference=escrow_reference,
            expires_at=expires_at,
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

        self._assert_tx_unused(tx_hash, payment.id)
        if not self.chain.verify_payment_funding(payment, tx_hash):
            raise ValueError("payment_funding_event_not_found")

        payment.status = PaymentStatus.FUNDED
        payment.paid_at = now
        payment.tx_hash = tx_hash or self.chain.simulated_hash(payment.id)
        self._ledger(payment, "sender_debit", "sender_wallet", -payment.total_usdt, "USDT reserved")
        self._ledger(payment, "escrow_credit", "escrow", payment.amount_usdt, "Escrow funded")
        self._ledger(payment, "fee_accrual", "fee_treasury", payment.fee_usdt, "Fee accrued")

        if payment.auto_release:
            self._release(payment, tx_hash)

        self.session.commit()
        self.session.refresh(payment)
        return payment

    def release(self, payment_id: str, tx_hash: str | None = None) -> PaymentIntent:
        payment = self._get_payment(payment_id)
        if payment.status != PaymentStatus.FUNDED:
            raise ValueError("payment_not_funded")
        if utc_now() >= payment.expires_at:
            payment.status = PaymentStatus.EXPIRED
            self.session.commit()
            raise ValueError("payment_expired")
        self._assert_tx_unused(tx_hash, payment.id)
        if not self.chain.verify_payment_release(payment, tx_hash):
            raise ValueError("payment_release_event_not_found")
        self._release(payment, tx_hash)
        self.session.commit()
        self.session.refresh(payment)
        return payment

    def refund(self, payment_id: str, tx_hash: str | None = None) -> PaymentIntent:
        payment = self._get_payment(payment_id)
        if payment.status != PaymentStatus.FUNDED:
            raise ValueError("payment_not_refundable")
        self._assert_tx_unused(tx_hash, payment.id)
        if not self.chain.verify_payment_refund(payment, tx_hash):
            raise ValueError("payment_refund_event_not_found")
        payment.status = PaymentStatus.REFUNDED
        payment.refund_tx_hash = tx_hash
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
            "release_tx_hash": payment.release_tx_hash,
            "refund_tx_hash": payment.refund_tx_hash,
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

    def _release(self, payment: PaymentIntent, tx_hash: str | None = None) -> None:
        payment.status = PaymentStatus.RELEASED
        payment.released_at = utc_now()
        payment.release_tx_hash = tx_hash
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

    def _assert_tx_unused(self, tx_hash: str | None, payment_id: str) -> None:
        if not tx_hash:
            return
        existing = self.session.scalar(
            select(PaymentIntent).where(
                PaymentIntent.id != payment_id,
                or_(
                    PaymentIntent.tx_hash == tx_hash,
                    PaymentIntent.release_tx_hash == tx_hash,
                    PaymentIntent.refund_tx_hash == tx_hash,
                ),
            )
        )
        if existing is not None:
            raise ValueError("tx_hash_already_used")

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
