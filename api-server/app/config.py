from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # Database
    database_host: str = "localhost"
    database_port: int = 5432
    database_name: str = "postgres"
    database_user: str = "postgres"
    database_password: str = "postgres"
    # The CA certificate that signed the database server's certificate. Set, the connection uses
    # TLS and checks the server against it; unset, the connection is plain.
    database_ssl_root_cert: str | None = None
    # verify-full checks the certificate names the host connected to; verify-ca checks only that
    # the CA signed it.
    database_sslmode: str = "verify-full"

    # Redis
    redis_host: str = "localhost"
    redis_port: int = 6379

    # Language model: any server that speaks the OpenAI API (llama.cpp, Private AI Services,
    # OpenAI). Unset, the AI endpoints answer 503 and everything else works as before.
    llm_base_url: str | None = None
    llm_model: str = "default"
    llm_api_key: str | None = None
    llm_timeout: float = 120.0
    # The CA that signed the model endpoint's certificate, for the model's client alone: unset,
    # the system's trust store. SSL_CERT_FILE is not used for it, as httpx opens that file for
    # every client whenever it is set.
    llm_ca_file: str | None = None

    # Service discovery (for health checks & connectivity)
    frontend_host: str = "frontend"
    adsb_sync_host: str = "adsb-sync"
    adsb_sync_port: int = 9090
    postgres_exporter_host: str = "postgres-exporter"
    valkey_exporter_host: str = "valkey-exporter"

    # Application
    debug: bool = False
    log_level: str = "INFO"

    @property
    def database_url(self) -> str:
        return (
            f"postgresql+asyncpg://{self.database_user}:{self.database_password}"
            f"@{self.database_host}:{self.database_port}/{self.database_name}"
        )

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
