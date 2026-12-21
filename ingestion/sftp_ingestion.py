"""SFTP exercise: upload then download a file against the local test server."""
from __future__ import annotations

import argparse
import posixpath
from pathlib import Path

import paramiko

from ingestion.common import ConfigError, get_logger, load_env, require_env, retry

log = get_logger("sftp_ingestion")


@retry(attempts=3, base_delay=1.0, exceptions=(paramiko.SSHException, OSError))
def connect(host: str, port: int, user: str, password: str) -> paramiko.SFTPClient:
    transport = paramiko.Transport((host, port))
    transport.connect(username=user, password=password)
    return paramiko.SFTPClient.from_transport(transport)


def upload(sftp: paramiko.SFTPClient, local: Path, remote_dir: str) -> str:
    if not local.is_file():
        raise FileNotFoundError(f"Local file not found: {local}")
    remote = posixpath.join(remote_dir, local.name)
    sftp.put(str(local), remote)
    log.info("uploaded %s -> %s", local, remote)
    return remote


def download(sftp: paramiko.SFTPClient, remote: str, local: Path) -> Path:
    local.parent.mkdir(parents=True, exist_ok=True)
    sftp.get(remote, str(local))
    log.info("downloaded %s -> %s", remote, local)
    return local


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--file", type=Path, default=Path("datasets/customers/customers.csv"))
    p.add_argument("--out-dir", type=Path, default=Path("data_out/sftp"))
    a = p.parse_args(argv)
    load_env()
    try:
        c = require_env("SFTP_HOST", "SFTP_PORT", "SFTP_USER", "SFTP_PASSWORD", "SFTP_REMOTE_DIR")
        sftp = connect(c["SFTP_HOST"], int(c["SFTP_PORT"]), c["SFTP_USER"], c["SFTP_PASSWORD"])
        try:
            remote = upload(sftp, a.file, c["SFTP_REMOTE_DIR"])
            download(sftp, remote, a.out_dir / a.file.name)
        finally:
            sftp.close()
    except ConfigError as exc:
        log.error("%s", exc)
        return 2
    except Exception as exc:  # noqa: BLE001
        log.error("SFTP exercise failed: %s", exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
