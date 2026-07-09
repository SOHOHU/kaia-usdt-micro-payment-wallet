from __future__ import annotations

from typing import Annotated, Iterator

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.config import Settings, get_settings
from backend.app.database import build_engine, init_db, make_session_factory
from backend.app.models import Beneficiary, CorridorConfig, LedgerEntry, PaymentIntent, User
from backend.app.schemas import PaymentActionRequest, PaymentCreateRequest, QuoteRequest
from backend.app.seed import seed_demo_data
from backend.app.services import PaymentService, money_str


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    settings.validate_startup()
    engine = build_engine(settings.database_url)
    session_factory = make_session_factory(engine)
    init_db(engine)
    if settings.seed_demo_data:
        with session_factory() as seed_session:
            seed_demo_data(seed_session)

    app = FastAPI(title=settings.app_name, version="2.0.0")
    app.state.settings = settings
    app.state.SessionLocal = session_factory
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            origin.strip()
            for origin in settings.allowed_origins.split(",")
            if origin.strip()
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def get_db() -> Iterator[Session]:
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    def payment_service(db: Session = Depends(get_db)) -> PaymentService:
        return PaymentService(db, settings)

    def require_write_access(
        x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
    ) -> None:
        if settings.app_env.lower() == "production" and x_api_key != settings.api_key:
            raise HTTPException(status_code=401, detail="api_key_required")

    @app.get("/health")
    def health() -> dict:
        return {
            "status": "ok",
            "network": "kaia-kairos",
            "chain_id": settings.kaia_chain_id,
            "simulate_chain": settings.simulate_chain,
        }

    @app.get("/api/config")
    def config() -> dict:
        return {
            "app_name": settings.app_name,
            "kaia_chain_id": settings.kaia_chain_id,
            "kaia_rpc_url": settings.kaia_rpc_url,
            "usdt_contract_address": settings.usdt_contract_address,
            "escrow_contract_address": settings.escrow_contract_address,
            "simulate_chain": settings.simulate_chain,
            "supported_locales": ["en", "ko", "ja", "vi", "fil", "th"],
        }

    @app.get("/api/users/demo")
    def demo_user(db: Session = Depends(get_db)) -> dict:
        user = db.get(User, "demo-user")
        return {
            "id": user.id,
            "display_name": user.display_name,
            "locale": user.locale,
            "country": user.country,
            "wallet_address": user.wallet_address,
            "balance_usdt": "248.750000",
        }

    @app.get("/api/corridors")
    def corridors(db: Session = Depends(get_db)) -> list[dict]:
        rows = db.scalars(select(CorridorConfig)).all()
        return [
            {
                "source_country": row.source_country,
                "destination_country": row.destination_country,
                "local_currency": row.local_currency,
                "fx_rate": str(row.fx_rate),
                "fee_bps": row.fee_bps,
                "fixed_fee_usdt": money_str(row.fixed_fee_usdt),
                "eta_seconds": row.eta_seconds,
                "enabled": row.enabled,
            }
            for row in rows
        ]

    @app.get("/api/beneficiaries")
    def beneficiaries(
        user_id: str = Query(default="demo-user"),
        db: Session = Depends(get_db),
    ) -> list[dict]:
        rows = db.scalars(select(Beneficiary).where(Beneficiary.user_id == user_id)).all()
        return [
            {
                "id": row.id,
                "display_name": row.display_name,
                "country": row.country,
                "wallet_address": row.wallet_address,
                "relationship": row.relationship,
                "allowlisted": row.allowlisted,
            }
            for row in rows
        ]

    @app.post("/api/remittance/quote")
    def quote(request: QuoteRequest, service: PaymentService = Depends(payment_service)) -> dict:
        try:
            return service.quote(request)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    @app.post("/api/payments")
    def create_payment(
        request: PaymentCreateRequest,
        _write_access: None = Depends(require_write_access),
        service: PaymentService = Depends(payment_service),
    ) -> dict:
        try:
            payment = service.create_payment(request)
            return service.serialize_payment(payment)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except PermissionError as exc:
            raise HTTPException(status_code=422, detail={"risk_flags": str(exc).split(",")})
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.get("/api/payments")
    def list_payments(
        status: str | None = Query(default=None),
        flow_type: str | None = Query(default=None),
        db: Session = Depends(get_db),
        service: PaymentService = Depends(payment_service),
    ) -> list[dict]:
        stmt = select(PaymentIntent).order_by(PaymentIntent.created_at.desc())
        if status:
            stmt = stmt.where(PaymentIntent.status == status.upper())
        if flow_type:
            stmt = stmt.where(PaymentIntent.flow_type == flow_type.upper())
        return [service.serialize_payment(row) for row in db.scalars(stmt).all()]

    @app.get("/api/payments/by-slug/{payment_slug}")
    def get_payment_by_slug(
        payment_slug: str,
        db: Session = Depends(get_db),
        service: PaymentService = Depends(payment_service),
    ) -> dict:
        payment = db.scalar(
            select(PaymentIntent).where(PaymentIntent.payment_slug == payment_slug)
        )
        if payment is None:
            raise HTTPException(status_code=404, detail="payment_not_found")
        return service.serialize_payment(payment)

    @app.get("/api/payments/{payment_id}")
    def get_payment(
        payment_id: str,
        db: Session = Depends(get_db),
        service: PaymentService = Depends(payment_service),
    ) -> dict:
        payment = db.get(PaymentIntent, payment_id)
        if payment is None:
            raise HTTPException(status_code=404, detail="payment_not_found")
        return service.serialize_payment(payment)

    @app.post("/api/payments/{payment_id}/pay")
    def pay_payment(
        payment_id: str,
        request: PaymentActionRequest,
        _write_access: None = Depends(require_write_access),
        service: PaymentService = Depends(payment_service),
    ) -> dict:
        try:
            return service.serialize_payment(service.mark_paid(payment_id, request.tx_hash))
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except NotImplementedError as exc:
            raise HTTPException(status_code=501, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/payments/{payment_id}/release")
    def release_payment(
        payment_id: str,
        request: PaymentActionRequest,
        _write_access: None = Depends(require_write_access),
        service: PaymentService = Depends(payment_service),
    ) -> dict:
        try:
            return service.serialize_payment(service.release(payment_id, request.tx_hash))
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/payments/{payment_id}/refund")
    def refund_payment(
        payment_id: str,
        request: PaymentActionRequest,
        _write_access: None = Depends(require_write_access),
        service: PaymentService = Depends(payment_service),
    ) -> dict:
        try:
            return service.serialize_payment(service.refund(payment_id, request.tx_hash))
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.get("/api/payments/{payment_id}/ledger")
    def ledger(payment_id: str, db: Session = Depends(get_db)) -> list[dict]:
        rows = db.scalars(
            select(LedgerEntry)
            .where(LedgerEntry.payment_id == payment_id)
            .order_by(LedgerEntry.id.asc())
        ).all()
        return [
            {
                "id": row.id,
                "entry_type": row.entry_type,
                "account": row.account,
                "amount_usdt": money_str(row.amount_usdt),
                "description": row.description,
                "created_at": row.created_at.isoformat(),
            }
            for row in rows
        ]

    @app.get("/api/metrics")
    def metrics(service: PaymentService = Depends(payment_service)) -> dict:
        return service.metrics()

    @app.get("/api/compliance/risk-note")
    def risk_note() -> dict:
        return {
            "mvp_controls": [
                "allowlisted receivers",
                "corridor enablement",
                "per-flow transaction limits",
                "daily sender limit",
                "full payment and ledger audit trail",
            ],
            "production_requirements": [
                "KYC/KYB provider integration",
                "sanctions and wallet screening",
                "licensed fiat on/off-ramp partners",
                "fraud case management",
                "account recovery policy",
                "custody and key-management review",
            ],
        }

    return app


app = create_app()
