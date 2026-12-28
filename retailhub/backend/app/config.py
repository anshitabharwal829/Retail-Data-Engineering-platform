from pydantic import Field
from pydantic_settings import BaseSettings
from sqlalchemy.engine import URL


class Settings(BaseSettings):
    """Every value comes from an environment variable of the same name."""

    mysql_host: str = "localhost"
    mysql_port: int = 3306
    mysql_database: str = "retailhub"
    mysql_user: str = "retailhub"
    mysql_password: str = ""
    redis_url: str = "redis://localhost:6379/0"
    jwt_secret: str = Field(min_length=32)  # no default: the app refuses to start without it
    access_token_minutes: int = 15
    refresh_token_days: int = 7
    cookie_secure: bool = True  # docker-compose turns this off for http://localhost
    dev_mode: bool = False
    seed_password: str = ""
    meili_url: str = "http://localhost:7700"
    meili_master_key: str = ""
    meili_index: str = "products"
    seed_dir: str = "/seed"
    upi_delay_seconds: float = 2.0  # the mock UPI app "waits for approval"
    abandoned_cart_sweep: bool = True  # tests turn the background sweep off
    # Proxies in front of the API that append to X-Forwarded-For (docker-compose: the Vite dev server)
    trusted_proxy_hops: int = 0
    enable_hsts: bool = False  # turn on only when the site is served over HTTPS
    # The data platform's lake (phase B12): the dashboard reads its Gold Parquet with DuckDB
    lake_dir: str = "/data/lake"
    lake_cache_seconds: float = 300.0

    @property
    def database_url(self) -> URL:
        # URL.create escapes special characters in the password for us
        return URL.create(
            "mysql+aiomysql",
            username=self.mysql_user,
            password=self.mysql_password,
            host=self.mysql_host,
            port=self.mysql_port,
            database=self.mysql_database,
        )


settings = Settings()
