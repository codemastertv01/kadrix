from typer.testing import CliRunner

from factory.cli import app
from factory.doctor import run_checks
from factory.settings import Settings


def test_checks_flag_missing_fernet():
    checks = run_checks(Settings(_env_file=None, fernet_key=""))
    assert not next(c for c in checks if "FERNET" in c.name).ok


def test_doctor_runs():
    r = CliRunner().invoke(app, ["doctor"])
    assert "ffmpeg" in r.output
