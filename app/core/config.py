from typing import Optional
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_NAME: str = "eSusu"
    APP_ENV: str = "development"

    # Database
    DATABASE_URL: str 

    DATABASE_DIRECT_URL: str

    # Supabase (Auth and Storage)
    SUPABASE_URL: str
    SUPABASE_SERVICE_KEY: str
    SUPABASE_ANON_KEY: str
    SUPABASE_JWT_SECRET: str
    SUPABASE_STORAGE_BUCKET: str = "kyc-documents"

    # KYC
    KYC_PROVIDER: str = "mock"
    SMILE_ID_PARTNER_ID: Optional[str] = None
    SMILE_ID_API_KEY: Optional[str] = None
    SMILE_ID_BASE_URL: str = "https://testapi.smileidentity.com/v1"

    # CORS
    ALLOWED_ORIGINS: list[str] = ["http://localhost:3000", "https://esusu.app"]

    # Arkesel SMS
    ARKESEL_API_KEY: str
    ARKESEL_SENDER_ID: str = "eSusu"

    # Blockchain / Celo
    ENABLE_BLOCKCHAIN_SYNC: bool = False
    CELO_RPC_URL: str = "https://forno.celo.org"
    CELO_CHAIN_ID: int = 42220
    BLOCKCHAIN_START_BLOCK: Optional[int] = None
    BLOCKCHAIN_CONFIRMATIONS: int = 3
    BLOCKCHAIN_MAX_BLOCK_RANGE: int = 500
    BLOCKCHAIN_POLL_INTERVAL_SECONDS: int = 15
    GROUP_FACTORY_CONTRACT_ADDRESS: Optional[str] = None
    CGHS_TOKEN_ADDRESS: Optional[str] = None
    PLATFORM_WALLET_ADDRESS: Optional[str] = None
    PLATFORM_WALLET_PRIVATE_KEY: Optional[str] = None
    GAS_FUNDER_PRIVATE_KEY: Optional[str] = None
    USER_GAS_MIN_BALANCE_CELO: str = "0.01"
    USER_GAS_TOPUP_AMOUNT_CELO: str = "0.05"
    GAS_ALERT_MIN_BALANCE_CELO: str = "1"
    GAS_ALERT_RECIPIENT_USER_IDS: str = ""
    GAS_MONITOR_INTERVAL_SECONDS: int = 300
    CONTRACTS_ARTIFACTS_DIR: str = "../contracts/artifacts"
    CONTRIBUTION_TRANSACTION_FEE_RATE: str

    # Custodial wallet secrets
    WALLET_SECRET_BACKEND: str = "dev_file"
    DEV_WALLET_SECRET_DIR: str = "/tmp/esusu-wallet-secrets"

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )


settings = Settings()
