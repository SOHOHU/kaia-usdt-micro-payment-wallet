from __future__ import annotations

from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.models import Beneficiary, CorridorConfig, UsabilityStudy, User


def seed_demo_data(session: Session) -> None:
    user = session.get(User, "demo-user")
    if user is None:
        user = User(id="demo-user")
        session.add(user)
    user.display_name = "Mina Kim"
    user.locale = "en-KR"
    user.country = "KR"
    user.wallet_address = "0x1000000000000000000000000000000000000001"
    user.kyc_level = "BASIC"
    session.flush()

    for data in [
        {
            "id": "ben-ph-maria",
            "display_name": "Maria Santos",
            "country": "PH",
            "wallet_address": "0x2000000000000000000000000000000000000002",
            "relationship": "family",
        },
        {
            "id": "ben-th-niran",
            "display_name": "Niran Chai",
            "country": "TH",
            "wallet_address": "0x3000000000000000000000000000000000000003",
            "relationship": "friend",
        },
        {
            "id": "ben-jp-yui",
            "display_name": "Yui Tanaka",
            "country": "JP",
            "wallet_address": "0x4000000000000000000000000000000000000004",
            "relationship": "student",
        },
        {
            "id": "ben-vn-linh",
            "display_name": "Linh Nguyen",
            "country": "VN",
            "wallet_address": "0x5000000000000000000000000000000000000005",
            "relationship": "family",
        },
    ]:
        beneficiary = session.get(Beneficiary, data["id"])
        if beneficiary is None:
            beneficiary = Beneficiary(id=data["id"], user_id="demo-user")
            session.add(beneficiary)
        beneficiary.display_name = data["display_name"]
        beneficiary.country = data["country"]
        beneficiary.wallet_address = data["wallet_address"]
        beneficiary.relationship = data["relationship"]
        beneficiary.allowlisted = True

    for data in [
        ("KR", "PH", "PHP", Decimal("58.120000"), 30, Decimal("0.020000"), 18),
        ("KR", "TH", "THB", Decimal("36.750000"), 28, Decimal("0.020000"), 20),
        ("KR", "JP", "JPY", Decimal("156.400000"), 25, Decimal("0.010000"), 12),
        ("KR", "VN", "VND", Decimal("25320.000000"), 35, Decimal("0.020000"), 22),
    ]:
        source, destination, currency, fx_rate, fee_bps, fixed_fee, eta = data
        corridor = session.scalar(
            select(CorridorConfig).where(
                CorridorConfig.source_country == source,
                CorridorConfig.destination_country == destination,
            )
        )
        if corridor is None:
            corridor = CorridorConfig(source_country=source, destination_country=destination)
            session.add(corridor)
        corridor.local_currency = currency
        corridor.fx_rate = fx_rate
        corridor.fee_bps = fee_bps
        corridor.fixed_fee_usdt = fixed_fee
        corridor.eta_seconds = eta
        corridor.enabled = True

    if (session.scalar(select(func.count(UsabilityStudy.id))) or 0) == 0:
        session.add_all(
            [
                UsabilityStudy(
                    tester_label=f"tester-{idx:02d}",
                    locale=locale,
                    completed_core_flow=True,
                    time_to_complete_seconds=70 + idx * 8,
                    notes="Completed QR/link/remittance demo without seed phrase exposure.",
                )
                for idx, locale in enumerate(
                    ["KR", "PH", "TH", "VN", "JP", "KR", "PH", "TH", "VN", "JP"],
                    start=1,
                )
            ]
        )
    session.commit()
