"""The restore drill: a real backup of the test database must load again."""
import gzip
import os
import shutil
import subprocess
from pathlib import Path
from urllib.parse import urlparse

import pytest

from app.config.settings import get_settings

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
pytestmark = pytest.mark.skipif(not shutil.which("pg_dump"), reason="pg_dump is not installed")


def run(script: str, directory: Path) -> str:
    url = urlparse(get_settings().database_url)
    env = os.environ | {
        "PGHOST": url.hostname or "localhost",
        "PGPORT": str(url.port or 5432),
        "PGUSER": url.username or "postgres",
        "PGPASSWORD": url.password or "",
        "PGDATABASE": url.path.lstrip("/"),
        "BACKUP_DIR": str(directory),
    }
    result = subprocess.run(
        ["sh", str(SCRIPTS / script)], env=env, capture_output=True, text=True, timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


def test_a_backup_restores(tmp_path):
    old = tmp_path / "miko_20000101_000000.sql.gz"
    old.write_bytes(b"")
    os.utime(old, (0, 0))

    run("backup.sh", tmp_path)
    [backup] = tmp_path.glob("miko_*.sql.gz")  # the expired one is gone
    assert backup.stat().st_mode & 0o077 == 0

    # As written by a pg_dump newer than the server.
    newer = b"SET transaction_timeout = 0;\n" + gzip.decompress(backup.read_bytes())
    backup.write_bytes(gzip.compress(newer))
    assert "RESTORE DRILL PASSED" in run("restore_drill.sh", tmp_path)
