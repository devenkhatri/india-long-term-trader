import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scheduler" / "install.sh"


def _run(*args):
    return subprocess.run(["sh", str(SCRIPT), *args], capture_output=True, text=True, check=True).stdout


def test_install_dry_run_renders_plist():
    out = _run("--dry-run")
    project = str(SCRIPT.parent.parent)
    assert "<string>com.invest.alerts</string>" in out
    assert f"<string>{project}</string>" in out and "<string>alerts-run</string>" in out
    assert "__" not in out
    assert out.count("<key>Weekday</key>") == 5
    assert "<key>Hour</key><integer>16</integer><key>Minute</key><integer>15</integer>" in out
    assert "launchctl bootstrap gui/" in out
    assert "data/logs/alerts.log" in out


def test_uninstall_dry_run():
    out = _run("--uninstall", "--dry-run")
    assert "launchctl bootout gui/" in out
