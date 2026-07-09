from __future__ import annotations


def test_quote_keeps_total_cost_under_half_percent(client):
    response = client.post(
        "/api/remittance/quote",
        json={
            "source_country": "KR",
            "destination_country": "PH",
            "amount_usdt": "100.00",
            "flow_type": "REMITTANCE",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["fee_percent"] == "0.3200"
    assert payload["success_criterion_met"] is True
    assert payload["eta_seconds"] == 18


def test_payment_link_lifecycle_writes_ledger(client):
    created = client.post(
        "/api/payments",
        json={
            "sender_user_id": "demo-user",
            "source_country": "KR",
            "destination_country": "PH",
            "amount_usdt": "24.50",
            "flow_type": "LINK",
            "beneficiary_id": "ben-ph-maria",
            "memo": "Dorm supplies",
        },
    )
    assert created.status_code == 200
    payment = created.json()
    assert payment["status"] == "PENDING"
    assert payment["payment_url"].endswith(payment["payment_slug"])

    paid = client.post(f"/api/payments/{payment['id']}/pay", json={})
    assert paid.status_code == 200
    assert paid.json()["status"] == "FUNDED"
    assert paid.json()["tx_hash"].startswith("0x")

    released = client.post(f"/api/payments/{payment['id']}/release", json={})
    assert released.status_code == 200
    assert released.json()["status"] == "RELEASED"

    ledger = client.get(f"/api/payments/{payment['id']}/ledger")
    assert ledger.status_code == 200
    entry_types = [entry["entry_type"] for entry in ledger.json()]
    assert entry_types == [
        "intent_created",
        "sender_debit",
        "escrow_credit",
        "fee_accrual",
        "receiver_credit",
        "escrow_debit",
    ]


def test_payment_link_can_be_loaded_by_slug(client):
    created = client.post(
        "/api/payments",
        json={
            "sender_user_id": "demo-user",
            "source_country": "KR",
            "destination_country": "JP",
            "amount_usdt": "10.00",
            "flow_type": "LINK",
            "beneficiary_id": "ben-jp-yui",
            "memo": "Study books",
        },
    )
    assert created.status_code == 200
    payment = created.json()

    loaded = client.get(f"/api/payments/by-slug/{payment['payment_slug']}")
    assert loaded.status_code == 200
    assert loaded.json()["id"] == payment["id"]


def test_pending_payment_refund_is_rejected(client):
    created = client.post(
        "/api/payments",
        json={
            "sender_user_id": "demo-user",
            "source_country": "KR",
            "destination_country": "TH",
            "amount_usdt": "15.00",
            "flow_type": "LINK",
            "beneficiary_id": "ben-th-niran",
        },
    )
    assert created.status_code == 200
    payment = created.json()

    refund = client.post(f"/api/payments/{payment['id']}/refund", json={})
    assert refund.status_code == 400
    assert refund.json()["detail"] == "payment_not_refundable"


def test_unallowlisted_receiver_is_blocked(client):
    response = client.post(
        "/api/payments",
        json={
            "sender_user_id": "demo-user",
            "source_country": "KR",
            "destination_country": "PH",
            "amount_usdt": "5.00",
            "flow_type": "QR",
            "receiver_address": "0x9999999999999999999999999999999999999999",
        },
    )

    assert response.status_code == 422
    assert "receiver_not_allowlisted" in response.json()["detail"]["risk_flags"]
