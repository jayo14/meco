import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("module", ["app.runner", "app.telegram.bot", "app.telegram.client"])
def test_entry_points_import_on_their_own(module, tmp_path):
    """A fresh interpreter, because other tests' imports would hide a cycle."""
    result = subprocess.run(  # noqa: PLW1510 -- the test checks the code itself

        [sys.executable, "-c", f"import {module}"],
        cwd=tmp_path,  # importing the channel reader creates its session file
        capture_output=True,
        text=True,
        env={"TELEGRAM_API_ID": "1", "TELEGRAM_API_HASH": "a" * 32, "PATH": "", "PYTHONPATH": str(ROOT)},
    )
    assert result.returncode == 0, result.stderr[-2000:]
