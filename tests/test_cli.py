import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run(*args):
    return subprocess.run([sys.executable, "-m", "engine", *args], cwd=ROOT,
                          capture_output=True, text=True)


def test_cli_version_json():
    r = run("version")
    assert r.returncode == 0
    out = json.loads(r.stdout)
    assert out["ok"] is True and out["data"] == {"version": "0.1.0"}
    assert out["sources"] == [] and out["warnings"] == []


def test_cli_unknown_command_fails():
    r = run("bogus")
    assert r.returncode == 1
    assert json.loads(r.stdout)["ok"] is False
