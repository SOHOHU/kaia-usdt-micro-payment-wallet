from __future__ import annotations


def test_metrics_track_success_rate_and_usability_target(client):
    create_response = client.post(
        "/api/payments",
        json={
            "sender_user_id": "demo-user",
            "source_country": "KR",
            "destination_country": "TH",
            "amount_usdt": "8.75",
            "flow_type": "QR",
            "beneficiary_id": "ben-th-niran",
        },
    )
    assert create_response.status_code == 200
    payment = create_response.json()

    paid_response = client.post(f"/api/payments/{payment['id']}/pay", json={})
    assert paid_response.status_code == 200
    assert paid_response.json()["status"] == "RELEASED"

    metrics = client.get("/api/metrics")
    assert metrics.status_code == 200
    payload = metrics.json()
    assert payload["payments_by_status"]["RELEASED"] == 1
    assert payload["flows"]["QR"]["released"] == 1
    assert payload["usability_study"]["target_met"] is True
    assert payload["success_criterion_met"] is True

