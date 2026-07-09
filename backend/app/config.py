from __future__ import annotations

import os
from dataclasses import dataclass, replace

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    app_name: str = "Kaia USDT Micro-Payment Wallet"
    app_env: str = "development"
    api_key: str = ""
    database_url: str = "sqlite:///./kaia_wallet.db"
    frontend_base_url: str = "http://localhost:5173"
    kaia_rpc_url: str = "https://public-en-kairos.node.kaia.io"
    kaia_chain_id: int = 1001
    usdt_contract_address: str = "0x0000000000000000000000000000000000000000"
    escrow_contract_address: str = "0x0000000000000000000000000000000000000000"
    allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    simulate_chain: bool = True
    seed_demo_data: bool = True
    max_micro_payment_usdt: str = "50.00"
    max_remittance_usdt: str = "500.00"
    daily_limit_usdt: str = "1000.00"

    def with_database_url(self, database_url: str) -> "Settings":
        return replace(self, database_url=database_url)

    def validate_startup(self) -> None:
        if self.app_env.lower() != "production":
            return

        errors: list[str] = []
        if self.simulate_chain:
            errors.append("SIMULATE_CHAIN must be false")
        if self.seed_demo_data:
            errors.append("SEED_DEMO_DATA must be false")
        if not self.api_key:
            errors.append("API_KEY is required")
        if self.database_url.startswith("sqlite"):
            errors.append("DATABASE_URL must use a production database")
        if "localhost" in self.allowed_origins or "127.0.0.1" in self.allowed_origins:
            errors.append("ALLOWED_ORIGINS must not include localhost")
        if self.usdt_contract_address.lower() == "0x0000000000000000000000000000000000000000":
            errors.append("USDT_CONTRACT_ADDRESS is required")
        if self.escrow_contract_address.lower() == "0x0000000000000000000000000000000000000000":
            errors.append("ESCROW_CONTRACT_ADDRESS is required")
        if self.kaia_chain_id <= 0:
            errors.append("KAIA_CHAIN_ID must be positive")
        if errors:
            raise RuntimeError("production_config_invalid: " + "; ".join(errors))


def get_settings() -> Settings:
    return Settings(
        app_env=os.getenv("APP_ENV", Settings.app_env),
        api_key=os.getenv("API_KEY", Settings.api_key),
        database_url=os.getenv("DATABASE_URL", Settings.database_url),
        frontend_base_url=os.getenv("FRONTEND_BASE_URL", Settings.frontend_base_url),
        kaia_rpc_url=os.getenv("KAIA_RPC_URL", Settings.kaia_rpc_url),
        kaia_chain_id=int(os.getenv("KAIA_CHAIN_ID", str(Settings.kaia_chain_id))),
        usdt_contract_address=os.getenv(
            "USDT_CONTRACT_ADDRESS", Settings.usdt_contract_address
        ),
        escrow_contract_address=os.getenv(
            "ESCROW_CONTRACT_ADDRESS", Settings.escrow_contract_address
        ),
        allowed_origins=os.getenv("ALLOWED_ORIGINS", Settings.allowed_origins),
        simulate_chain=os.getenv("SIMULATE_CHAIN", "true").lower() != "false",
        seed_demo_data=os.getenv("SEED_DEMO_DATA", "true").lower() != "false",
        max_micro_payment_usdt=os.getenv(
            "MAX_MICRO_PAYMENT_USDT", Settings.max_micro_payment_usdt
        ),
        max_remittance_usdt=os.getenv(
            "MAX_REMITTANCE_USDT", Settings.max_remittance_usdt
        ),
        daily_limit_usdt=os.getenv("DAILY_LIMIT_USDT", Settings.daily_limit_usdt),
    )
