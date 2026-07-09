from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.config import Settings
from backend.app.main import create_app
from backend.app.models import PaymentFlow, PaymentIntent, PaymentStatus, User
from backend.app.services import (
    PAYMENT_FUNDED_TOPIC,
    PAYMENT_REFUNDED_TOPIC,
    PAYMENT_RELEASED_TOPIC,
    ChainGateway,
    EscrowPaymentState,
    memo_hash,
    topic_address,
)


def _word(value: int) -> str:
    return hex(value)[2:].rjust(64, "0")


def test_production_mode_requires_chain_event_for_payment(tmp_path):
    app = create_app(
        Settings(
            database_url=f"sqlite:///{tmp_path / 'prod_mode.db'}",
            simulate_chain=False,
        )
    )
    with TestClient(app) as client:
        created = client.post(
            "/api/payments",
            json={
                "sender_user_id": "demo-user",
                "source_country": "KR",
                "destination_country": "PH",
                "amount_usdt": "20.00",
                "flow_type": "LINK",
                "beneficiary_id": "ben-ph-maria",
            },
        )
        assert created.status_code == 200
        payment = created.json()

        paid = client.post(
            f"/api/payments/{payment['id']}/pay",
            json={"tx_hash": "0xabc"},
        )
        assert paid.status_code == 400
        assert paid.json()["detail"] in {
            "escrow_contract_not_configured",
            "tx_not_found",
        }


def test_production_config_refuses_unsafe_defaults(tmp_path):
    settings = Settings(
        app_env="production",
        database_url=f"sqlite:///{tmp_path / 'unsafe.db'}",
        api_key="secret",
        simulate_chain=True,
    )

    try:
        create_app(settings)
    except RuntimeError as exc:
        assert "production_config_invalid" in str(exc)
        assert "SIMULATE_CHAIN must be false" in str(exc)
        assert "DATABASE_URL must use a production database" in str(exc)
    else:
        raise AssertionError("unsafe production config should fail startup")


def test_chain_gateway_matches_expected_escrow_events():
    settings = Settings(
        simulate_chain=False,
        escrow_contract_address="0x107AA1313BDee194931D6F2E382a9f870e69738e",
    )
    gateway = ChainGateway(settings)
    payment = PaymentIntent(
        id="pay_test",
        flow_type=PaymentFlow.LINK,
        status=PaymentStatus.PENDING,
        sender_user_id="demo-user",
        receiver_address="0x2000000000000000000000000000000000000002",
        source_country="KR",
        destination_country="PH",
        amount_usdt="1.000000",
        fee_usdt="0.003200",
        total_usdt="1.003200",
        local_currency="PHP",
        fx_rate="58.120000",
        local_amount_estimate="58.12",
        eta_seconds=18,
        memo="Kairos production receipt smoke",
        escrow_reference="0x" + "12" * 32,
        expires_at=datetime.now(timezone.utc).replace(tzinfo=None),
        sender=User(
            id="demo-user",
            display_name="Mina Kim",
            country="KR",
            wallet_address="0x77Ed7f6455FE291728A48785090292e3D10F53Bb",
        ),
    )
    funded_receipt = {
        "status": "0x1",
        "logs": [
            {
                "address": settings.escrow_contract_address,
                "topics": [
                    PAYMENT_FUNDED_TOPIC,
                    payment.escrow_reference,
                    topic_address("0x77Ed7f6455FE291728A48785090292e3D10F53Bb"),
                    topic_address(payment.receiver_address),
                ],
                "data": "0x" + _word(1_000_000) + _word(3_200) + _word(1),
            }
        ],
    }
    released_receipt = {
        "status": "0x1",
        "logs": [
            {
                "address": settings.escrow_contract_address,
                "topics": [
                    PAYMENT_RELEASED_TOPIC,
                    payment.escrow_reference,
                    topic_address(payment.receiver_address),
                ],
                "data": "0x" + _word(1_000_000) + _word(3_200),
            }
        ],
    }
    refunded_receipt = {
        "status": "0x1",
        "logs": [
            {
                "address": settings.escrow_contract_address,
                "topics": [
                    PAYMENT_REFUNDED_TOPIC,
                    payment.escrow_reference,
                    topic_address("0x77Ed7f6455FE291728A48785090292e3D10F53Bb"),
                ],
                "data": "0x" + _word(1_003_200),
            }
        ],
    }
    gateway._fetch_payment_state = lambda _: EscrowPaymentState(
        payer="0x77Ed7f6455FE291728A48785090292e3D10F53Bb",
        receiver=payment.receiver_address,
        amount=1_000_000,
        fee=3_200,
        expires_at=int(payment.expires_at.replace(tzinfo=timezone.utc).timestamp()),
        memo_hash=memo_hash(payment.memo),
        flow=1,
        status=2,
    )

    assert gateway._has_payment_funded(funded_receipt, payment) is True
    assert gateway._has_payment_released(released_receipt, payment) is True
    assert gateway._has_payment_refunded(refunded_receipt, payment) is True
    assert gateway._payment_state_matches(payment, allowed_statuses={2}) is True
