from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuración del servicio. Se lee de variables de entorno."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = (
        "postgresql+psycopg2://elections:elections@elections-db:5432/elections"
    )
    admin_api_key: str = "dev-admin-key"
    cors_origins: str = "http://localhost:3000"
    seed_data: bool = True
    db_connect_retries: int = 30
    db_connect_delay_seconds: float = 1.0
    # Pool de conexiones por proceso (uvicorn --workers). Total de conexiones:
    # workers × (pool_size + max_overflow); debe quedar bajo max_connections
    # de PostgreSQL (100). pool_timeout menor que el timeout del gateway (5 s)
    # para fallar rápido en vez de procesar peticiones ya abandonadas.
    db_pool_size: int = 10
    db_max_overflow: int = 10
    db_pool_timeout: float = 3.0
    # R2 · Cache-Aside (app/cache.py). Apagada por defecto: se enciende con CACHE_ENABLED=true sin reconstruir.
    cache_enabled: bool = False
    cache_url: str = "redis://agr-cache-db:6379/0"
    cache_ttl_seconds: int = 5
    cache_timeout_seconds: float = 0.2

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


settings = Settings()
