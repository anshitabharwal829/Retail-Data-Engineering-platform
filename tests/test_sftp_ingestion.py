import pytest

from ingestion import sftp_ingestion


class FakeSFTP:
    def __init__(self):
        self.store = {}

    def put(self, local, remote):
        with open(local, "rb") as f:
            self.store[remote] = f.read()

    def get(self, remote, local):
        with open(local, "wb") as f:
            f.write(self.store[remote])


def test_upload_download_roundtrip(tmp_path):
    src = tmp_path / "a.csv"
    src.write_text("x,y\n1,2\n")
    s = FakeSFTP()
    remote = sftp_ingestion.upload(s, src, "upload")
    assert remote == "upload/a.csv"
    out = sftp_ingestion.download(s, remote, tmp_path / "dl" / "a.csv")
    assert out.read_text() == src.read_text()


def test_upload_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        sftp_ingestion.upload(FakeSFTP(), tmp_path / "none", "upload")
