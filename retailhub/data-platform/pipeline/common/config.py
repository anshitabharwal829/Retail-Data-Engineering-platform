"""Settings for every pipeline job, read from environment variables (docker-compose passes .env).

Nothing secret has a default: a missing database password is an error when a job needs it.
"""

import os
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.engine import URL


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    source_dir: Path  # the exported files (phase B1)
    landing_dir: Path  # raw copies, the entry to the Bronze layer
    watermark_file: Path  # where incremental extracts stopped, per dataset
    mysql_host: str
    mysql_port: int
    mysql_database: str
    db_user: str
    db_password: str
    api_base_url: str

    @property
    def database_url(self) -> URL:
        if not self.db_password:
            raise RuntimeError("PIPELINE_DB_PASSWORD is not set (see .env.example)")
        # URL.create escapes special characters in the password
        return URL.create(
            "mysql+pymysql",
            username=self.db_user,
            password=self.db_password,
            host=self.mysql_host,
            port=self.mysql_port,
            database=self.mysql_database,
            query={"charset": "utf8mb4"},
        )


def load_settings() -> Settings:
    """Read the environment now (not at import), so tests can change it."""
    data_dir = Path(os.environ.get("DATA_DIR", "data"))
    return Settings(
        data_dir=data_dir,
        source_dir=Path(os.environ.get("SOURCE_DIR", data_dir / "exports")),
        landing_dir=Path(os.environ.get("LANDING_DIR", data_dir / "landing")),
        watermark_file=Path(os.environ.get("WATERMARK_FILE", data_dir / "watermarks.json")),
        mysql_host=os.environ.get("MYSQL_HOST", "127.0.0.1"),
        mysql_port=int(os.environ.get("MYSQL_PORT", "3307")),
        mysql_database=os.environ.get("MYSQL_DATABASE", "retailhub"),
        db_user=os.environ.get("PIPELINE_DB_USER", "pipeline_reader"),
        db_password=os.environ.get("PIPELINE_DB_PASSWORD", ""),
        api_base_url=os.environ.get("API_BASE_URL", "http://localhost:8000"),
    )
