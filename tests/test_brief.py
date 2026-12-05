import json
import os
import re
import shutil
import stat
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BRIEF = ROOT / "scheduler" / "brief.sh"
INSTALL = ROOT / "scheduler" / "install.sh"


def _fake_bin(tmp_path):
    b = tmp_path / "bin"
    b.mkdir()
    for name in ("claude", "uv"):
        p = b / name
        p.write_text("#!/bin/sh\nexit 0\n")
        p.chmod(p.stat().st_mode | stat.S_IEXEC)
    return b


def _env(tmp_path, **extra):
    b = _fake_bin(tmp_path)
    env = {"PATH": f"{b}:/usr/bin:/bin", "HOME": str(tmp_path), **extra}
    return env, b


def _brief(tmp_path):
    env, b = _env(tmp_path)
    out = subprocess.run(["sh", str(BRIEF), "--dry-run"], capture_output=True, text=True, check=True, env=env).stdout
    return out, b


def _allowed(out):
    m = re.search(r'--allowedTools "([^"]*)"', out)
    assert m, out
    return m.group(1).split(",")


def test_brief_dry_run_has_no_order_or_write_tools(tmp_path):
    out, _ = _brief(tmp_path)
    tools = _allowed(out)
    cmds = ["market-pulse", "news-classify", "smart-money", "smart-scan", "alerts-unseen", "events", "watch-list",
            "broker-list", "thesis-list", "track-record", "stock-check", "results", "fundamentals"]
    bash = [t for t in tools if t.startswith("Bash(")]
    assert sorted(bash) == sorted([f"Bash(uv run python -m engine {c}{x})" for c in cmds for x in ("", " *")])
    assert [t for t in tools if not t.startswith("Bash(")] == ["WebSearch", "WebFetch", "Read"]
    assert "Bash(uv run python -m engine *)" not in tools
    low = out.lower()
    for bad in ("order", "write", "edit", "mcp__", "place", "buy", "sell"):
        assert bad not in " ".join(tools).lower()
    assert "/morning-brief" in out and "-p" in out


def test_brief_dry_run_uses_absolute_paths(tmp_path):
    out, b = _brief(tmp_path)
    assert out.split()[0] == str(b / "claude") or str(b / "claude") in out
    assert f"{b}/claude" in out
    assert f"{b}/uv" in out
    assert str(ROOT) in out


def test_install_dry_run_includes_brief_plist_with_time(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "settings.json").write_text(json.dumps({"brief_time": "07:45"}))
    env, _ = _env(tmp_path, INVEST_DATA_DIR=str(data))
    real_uv = shutil.which("uv")
    env["PATH"] = str(Path(real_uv).parent) + os.pathsep + "/usr/bin:/bin"  # real uv reads settings
    out = subprocess.run(["sh", str(INSTALL), "--brief", "--dry-run"], capture_output=True, text=True, check=True, env=env).stdout
    assert "<string>com.invest.alerts</string>" in out
    assert "<string>com.invest.brief</string>" in out
    brief_part = out.split("<string>com.invest.brief</string>")[1]
    assert "<key>Hour</key><integer>7</integer><key>Minute</key><integer>45</integer>" in brief_part
    assert brief_part.count("<key>Weekday</key>") == 5
    assert "brief.sh" in brief_part and "__" not in out
    un = subprocess.run(["sh", str(INSTALL), "--uninstall", "--dry-run"], capture_output=True, text=True, check=True, env=env).stdout
    assert "com.invest.alerts" in un and "com.invest.brief" in un


def test_brief_notification_args_not_shell():
    text = BRIEF.read_text()
    assert "osascript" in text
    assert "on run argv" in text
    # notification text passed as separate args, never interpolated into the script
    assert re.search(r'osascript\s+-e\s+\'[^\']*\'\s+(--\s+)?"\$', text)
    assert "do shell script" not in text
    assert "eval " not in text
    for line in text.splitlines():
        if "osascript" in line:
            assert '-e "' not in line


def test_final_m1_brief_disallows_mcp_and_writes(tmp_path):
    out, _ = _brief(tmp_path)
    m = re.search(r'--disallowedTools "([^"]*)"', out)
    assert m, out
    assert m.group(1).split(",") == ["mcp__*", "Write", "Edit", "MultiEdit", "NotebookEdit"]
    allowed = " ".join(_allowed(out))
    for state_changing in ("order-mode", "broker-register", "broker-remove", "profile-save", "holdings-import",
                           "watch-remove", "thesis-close", "order-record", "order-approve"):
        assert state_changing not in allowed
    text = BRIEF.read_text()
    assert text.count("--disallowedTools") == 2  # dry-run line and the real run
