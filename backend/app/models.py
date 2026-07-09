from __future__ import annotations

import enum
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Integer, JSON, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.database import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class PaymentFlow(str, enum.Enum):
    QR = "QR"
    LINK = "LINK"
    REMITTANCE = "REMITTANCE"


class PaymentStatus(str, enum.Enum):
    PENDING = "PENDING"
    FUNDED = "FUNDED"
    RELEASED = "RELEASED"
    REFUNDED = "REFUNDED"
    EXPIRED = "EXPIRED"
    FAILED = "FAILED"


class RiskDecision(str, enum.Enum):
    APPROVED = "APPROVED"
    REVIEW = "REVIEW"
    BLOCKED = "BLOCKED"


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    display_name: Mapped[str] = mapped_column(String(80), nullable=False)
    locale: Mapped[str] = mapped_column(String(10), default="en")
    country: Mapped[str] = mapped_column(String(2), nullable=False)
    wallet_address: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    kyc_level: Mapped[str] = mapped_column(String(20), default="BASIC")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)

    payments: Mapped[list["PaymentIntent"]] = relationship(back_populates="sender")


class Beneficiary(Base):
    __tablename__ = "beneficiaries"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    display_name: Mapped[str] = mapped_column(String(80), nullable=False)
    country: Mapped[str] = mapped_column(String(2), nullable=False)
    wallet_address: Mapped[str] = mapped_column(String(64), nullable=False)
    relationship: Mapped[str] = mapped_column(String(40), default="family")
    allowlisted: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class CorridorConfig(Base):
    __tablename__ = "corridor_configs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_country: Mapped[str] = mapped_column(String(2), nullable=False)
    destination_country: Mapped[str] = mapped_column(String(2), nullable=False)
    local_currency: Mapped[str] = mapped_column(String(8), nullable=False)
    fx_rate: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    fee_bps: Mapped[int] = mapped_column(Integer, nullable=False)
    fixed_fee_usdt: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    eta_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class PaymentIntent(Base):
    __tablename__ = "payment_intents"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    flow_type: Mapped[PaymentFlow] = mapped_column(Enum(PaymentFlow), nullable=False)
    status: Mapped[PaymentStatus] = mapped_column(
        Enum(PaymentStatus), default=PaymentStatus.PENDING, nullable=False
    )
    sender_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    beneficiary_id: Mapped[str | None] = mapped_column(ForeignKey("beneficiaries.id"))
    receiver_address: Mapped[str] = mapped_column(String(64), nullable=False)
    source_country: Mapped[str] = mapped_column(String(2), nullable=False)
    destination_country: Mapped[str] = mapped_column(String(2), nullable=False)
    amount_usdt: Mapped[Decimal] = mapped_column(Numeric(24, 6), nullable=False)
    fee_usdt: Mapped[Decimal] = mapped_column(Numeric(24, 6), nullable=False)
    total_usdt: Mapped[Decimal] = mapped_column(Numeric(24, 6), nullable=False)
    local_currency: Mapped[str] = mapped_column(String(8), nullable=False)
    fx_rate: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    local_amount_estimate: Mapped[Decimal] = mapped_column(Numeric(24, 2), nullable=False)
    eta_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    memo: Mapped[str] = mapped_column(String(160), default="")
    payment_slug: Mapped[str | None] = mapped_column(String(64), unique=True)
    qr_payload: Mapped[dict | None] = mapped_column(JSON)
    auto_release: Mapped[bool] = mapped_column(Boolean, default=False)
    risk_decision: Mapped[RiskDecision] = mapped_column(
        Enum(RiskDecision), default=RiskDecision.APPROVED, nullable=False
    )
    risk_flags: Mapped[list[str]] = mapped_column(JSON, default=list)
    escrow_reference: Mapped[str | None] = mapped_column(String(80))
    tx_hash: Mapped[str | None] = mapped_column(String(80))
    release_tx_hash: Mapped[str | None] = mapped_column(String(80))
    refund_tx_hash: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime)
    released_at: Mapped[datetime | None] = mapped_column(DateTime)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    sender: Mapped[User] = relationship(back_populates="payments")
    ledger_entries: Mapped[list["LedgerEntry"]] = relationship(back_populates="payment")


class LedgerEntry(Base):
    __tablename__ = "ledger_entries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    payment_id: Mapped[str] = mapped_column(ForeignKey("payment_intents.id"), nullable=False)
    entry_type: Mapped[str] = mapped_column(String(40), nullable=False)
    account: Mapped[str] = mapped_column(String(64), nullable=False)
    amount_usdt: Mapped[Decimal] = mapped_column(Numeric(24, 6), nullable=False)
    description: Mapped[str] = mapped_column(String(180), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)

    payment: Mapped[PaymentIntent] = relationship(back_populates="ledger_entries")


class UsabilityStudy(Base):
    __tablename__ = "usability_studies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tester_label: Mapped[str] = mapped_column(String(64), nullable=False)
    locale: Mapped[str] = mapped_column(String(10), nullable=False)
    completed_core_flow: Mapped[bool] = mapped_column(Boolean, default=False)
    time_to_complete_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    notes: Mapped[str] = mapped_column(String(200), default="")
