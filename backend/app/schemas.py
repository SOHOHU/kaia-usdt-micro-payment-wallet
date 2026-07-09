from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from backend.app.models import PaymentFlow


class QuoteRequest(BaseModel):
    model_config = ConfigDict(use_enum_values=True)

    source_country: str = Field(default="KR", min_length=2, max_length=2)
    destination_country: str = Field(min_length=2, max_length=2)
    amount_usdt: Decimal = Field(gt=Decimal("0"))
    flow_type: PaymentFlow = PaymentFlow.REMITTANCE


class PaymentCreateRequest(QuoteRequest):
    sender_user_id: str = "demo-user"
    beneficiary_id: str | None = None
    receiver_address: str | None = None
    memo: str = Field(default="", max_length=160)
    auto_release: bool = False


class PaymentActionRequest(BaseModel):
    tx_hash: str | None = None


class PaymentListQuery(BaseModel):
    status: str | None = None
    flow_type: Literal["QR", "LINK", "REMITTANCE"] | None = None

