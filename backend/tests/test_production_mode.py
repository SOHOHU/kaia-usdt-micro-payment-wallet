from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.config import Settings
from backend.app.main import create_app


def test_production_mode_does_not_accept_unverified_payment(tmp_path):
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
        assert paid.status_code == 501
        assert paid.json()["detail"] == "chain_event_verification_required"

