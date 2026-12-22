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
