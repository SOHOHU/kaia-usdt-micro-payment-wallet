from datetime import datetime
from sqlalchemy import String, Numeric, DateTime, Integer, Enum as SAEnum
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
import enum


class Base(DeclarativeBase):
    pass


class QuoteStatus(str, enum.Enum):
    RECEIVED = "RECEIVED"
    SELECTED = "SELECTED"
    EXPIRED = "EXPIRED"
    REJECTED = "REJECTED"


class MMStatus(str, enum.Enum):
    ACTIVE = "ACTIVE"
    SUSPENDED = "SUSPENDED"
    MAINTENANCE = "MAINTENANCE"


class QuoteHistory(Base):
    __tablename__ = "quote_history"

    quote_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    rfq_id: Mapped[str] = mapped_column(String(64), nullable=False)
    mm_id: Mapped[str] = mapped_column(String(50), nullable=False)
    symbol: Mapped[str] = mapped_column(String(20), nullable=False)
    bid_px: Mapped[float] = mapped_column(Numeric(18, 8), nullable=True)
    offer_px: Mapped[float] = mapped_column(Numeric(18, 8), nullable=True)
    order_qty: Mapped[float] = mapped_column(Numeric(18, 8), nullable=False)
    valid_until: Mapped[datetime] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(
        SAEnum(QuoteStatus), default=QuoteStatus.RECEIVED, nullable=False
    )
    received_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, nullable=False
    )


class TradeLedger(Base):
    __tablename__ = "trade_ledger"

    entry_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    cl_ord_id: Mapped[str] = mapped_column(String(64), nullable=False)
    pair_id: Mapped[str] = mapped_column(String(50), nullable=False)
    direction: Mapped[str] = mapped_column(String(10), nullable=False)  # BUY or SELL
    exec_price: Mapped[float] = mapped_column(Numeric(18, 8), nullable=False)
    exec_volume: Mapped[float] = mapped_column(Numeric(18, 8), nullable=False)
    cost_basis_prev: Mapped[float] = mapped_column(Numeric(18, 8), nullable=False)
    realized_pnl: Mapped[float] = mapped_column(Numeric(18, 8), nullable=False)
    settlement_ref: Mapped[str] = mapped_column(String(100), nullable=True)


class MMWhitelist(Base):
    __tablename__ = "mm_whitelist"

    mm_id: Mapped[str] = mapped_column(String(50), primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    sender_comp_id: Mapped[str] = mapped_column(String(50), nullable=False)
    socket_address: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(
        SAEnum(MMStatus), default=MMStatus.ACTIVE, nullable=False
    )
    reliability_score: Mapped[int] = mapped_column(Integer, nullable=False, default=90)
