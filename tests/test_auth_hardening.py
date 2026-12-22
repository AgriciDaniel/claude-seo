"""Wave A security and installer hardening regression tests.

Covers:
- Google OAuth endpoint allowlist enforcement and exception redaction (A2, SEC-5)
- Windows NTFS SID-based icacls before os.replace/Move-Item (A3)
- Bing/IndexNow config migration out of settings.json (AG4, SEC-1)
- Node 22+ LTS checks & pinned banana MCP check (DEP-3, DEP-4)
- No residual curl|bash or irm|iex hints; dataforseo uninstall.ps1 sys.argv[1] (TI-1, TI-2, AI1)
- setup_mcp.py getpass + --key-stdin + --api-key argv deprecation warnings (SEC-3)
"""

from __future__ import annotations

import importlib.util
import io
import json
import os
import re
import stat
import subprocess
import sys
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import google_auth  # noqa: E402


def _load_module(name: str, rel_path: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel_path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------------------
# A2 + SEC-5: Google OAuth endpoint allowlist & exception redaction
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad_token_uri",
    [
        "https://evil.example.com/token",
        "http://oauth2.googleapis.com/token",
        "https://oauth2.googleapis.com/token?extra=1",
        "https://oauth2.googleapis.com.evil.test/token",
        "file:///etc/passwd",
        "",
    ],
)
def test_refresh_oauth_token_rejects_untrusted_token_uri(monkeypatch, bad_token_uri):
    called = []
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **kw: called.append(a))
    client = {
        "client_id": "cid",
        "client_secret": "csecret",
        "token_uri": bad_token_uri,
    }
    with pytest.raises(ValueError, match="Untrusted OAuth token_uri"):
        google_auth._refresh_oauth_token(client, {"refresh_token": "rt"})
    assert called == []


@pytest.mark.parametrize(
    "bad_token_uri",
    [
        "https://attacker.test/token",
        "http://www.googleapis.com/oauth2/v4/token",
        "https://oauth2.googleapis.com/token/",
    ],
)
def test_exchange_code_rejects_untrusted_token_uri(monkeypatch, bad_token_uri):
    called = []
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **kw: called.append(a))
    client = {
        "client_id": "cid",
        "client_secret": "csecret",
        "token_uri": bad_token_uri,
    }
    with pytest.raises(ValueError, match="Untrusted OAuth token_uri"):
        google_auth._exchange_code(client, "auth-code", None, "verifier")
    assert called == []


@pytest.mark.parametrize(
    "bad_auth_uri",
    [
        "https://evil.example.com/o/oauth2/auth",
        "http://accounts.google.com/o/oauth2/auth",
        "https://accounts.google.com/o/oauth2/auth?redirect=evil",
    ],
)
def test_run_oauth_flow_rejects_untrusted_auth_uri(tmp_path, monkeypatch, bad_auth_uri):
    creds = tmp_path / "client_secret.json"
    creds.write_text(json.dumps({
        "installed": {
            "client_id": "cid",
            "client_secret": "csecret",
            "auth_uri": bad_auth_uri,
            "token_uri": "https://oauth2.googleapis.com/token",
        }
    }))
    opened = []
    monkeypatch.setattr("webbrowser.open", lambda url: opened.append(url))
    with pytest.raises(ValueError, match="Untrusted OAuth auth_uri"):
        google_auth.run_oauth_flow(str(creds))
    assert opened == []


def test_oauth_exception_redaction_strips_secrets_and_bounds_length(monkeypatch, capsys):
    secret_token = "ya29.a0SECRETACCESSTOKENVALUE"
    secret_refresh = "1//0gSECRETREFRESHTOKENVALUE"
    secret_client = "GOCSPX-SECRETCLIENTVALUE"
    long_tail = "x" * 500
    leaky = RuntimeError(
        f'failed with "access_token": "{secret_token}", '
        f"refresh_token={secret_refresh}&client_secret={secret_client} "
        f"Bearer {secret_token} {long_tail}"
    )

    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **kw: (_ for _ in ()).throw(leaky))
    client = {
        "client_id": "cid",
        "client_secret": secret_client,
        "token_uri": "https://oauth2.googleapis.com/token",
    }
    res = google_auth._refresh_oauth_token(client, {"refresh_token": secret_refresh})
    assert res is None
    err = capsys.readouterr().err
    assert secret_token not in err
    assert secret_refresh not in err
    assert secret_client not in err
    assert len(err.strip()) <= 260


# ---------------------------------------------------------------------------
# A3: Windows SID-based icacls before os.replace / Move-Item
# ---------------------------------------------------------------------------


def test_google_auth_write_private_json_applies_windows_sid_acl_before_replace(tmp_path, monkeypatch):
    target = tmp_path / "oauth-token.json"
    fake_sid = "S-1-5-21-987654321-111111111-222222222-1005"
    events = []
    real_replace = google_auth.os.replace

    def fake_run(cmd, **kwargs):
        events.append(("cmd", cmd))

        class _Res:
            returncode = 0
            stdout = f'"DOM\\alice","{fake_sid}"\n' if cmd[0] == "whoami" else ""
            stderr = ""

        return _Res()

    def spy_replace(src, dst):
        events.append(("replace", src, dst))
        return real_replace(src, dst)

    monkeypatch.setattr(google_auth.os, "name", "nt")
    monkeypatch.delenv("CLAUDE_SEO_WIN_SID", raising=False)
    monkeypatch.setattr(google_auth.subprocess, "run", fake_run)
    monkeypatch.setattr(google_auth.os, "replace", spy_replace)

    google_auth._write_private_json(str(target), {"access_token": "tok"})

    icacls_idx = next(i for i, e in enumerate(events) if e[0] == "cmd" and e[1][0] == "icacls")
    replace_idx = next(i for i, e in enumerate(events) if e[0] == "replace")
    assert icacls_idx < replace_idx
    icacls_cmd = events[icacls_idx][1]
    assert f"*{fake_sid}:F" in icacls_cmd
    assert icacls_cmd[1] == events[replace_idx][1]  # temp file, not final target


@pytest.mark.parametrize(
    "rel,temp_var",
    [
        ("extensions/dataforseo/install.ps1", "$TempConfigFile"),
        ("extensions/firecrawl/install.ps1", "$TempConfigFile"),
    ],
)
def test_ps1_mcp_installers_apply_sid_icacls_to_temp_before_move(rel, temp_var):
    text = (ROOT / rel).read_text(encoding="utf-8")
    assert "WindowsIdentity]::GetCurrent().User.Value" in text
    assert f'icacls {temp_var} /inheritance:r /grant:r "*$($Sid):F"' in text
    assert '"${env:USERNAME}:F"' not in text
    icacls_pos = text.index(f"icacls {temp_var}")
    move_pos = text.index(f"Move-Item -Path {temp_var}")
    assert icacls_pos < move_pos


# ---------------------------------------------------------------------------
# AG4 + SEC-1: Bing/IndexNow config migration
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "rel,expected_file",
    [
        ("extensions/bing-webmaster/install.sh", "bing-webmaster.json"),
        ("extensions/bing-webmaster/install.ps1", "bing-webmaster.json"),
    ],
)
def test_migrated_installers_do_not_write_keys_to_settings_json(rel, expected_file):
    text = (ROOT / rel).read_text(encoding="utf-8")
    assert expected_file in text
    assert "SETTINGS_JSON=" not in text
    assert "$SettingsJson" not in text
    assert ".claude/settings.json" not in text or "never into ~/.claude/settings.json" in text or "rather than ~/.claude/settings.json" in text or "kept out of ~/.claude/settings.json" in text
    assert 'setdefault("env"' not in text
    assert "setdefault('env'" not in text


def test_bing_webmaster_resolves_env_then_config_file(tmp_path, monkeypatch):
    pytest.importorskip("requests")
    import bing_webmaster

    cfg = tmp_path / "bing-webmaster.json"
    cfg.write_text(json.dumps({"BING_WEBMASTER_API_KEY": "from-config-key"}))
    monkeypatch.setattr(bing_webmaster, "BING_CONFIG_PATH", str(cfg))
    monkeypatch.setattr(bing_webmaster, "get_bing_api_key", lambda: "from-backlinks-key")

    monkeypatch.delenv("BING_WEBMASTER_API_KEY", raising=False)
    assert bing_webmaster.resolve_bing_api_key() == "from-config-key"

    monkeypatch.setenv("BING_WEBMASTER_API_KEY", "from-env-key")
    assert bing_webmaster.resolve_bing_api_key() == "from-env-key"


def test_indexnow_resolves_cli_then_env_then_config_file(tmp_path, monkeypatch):
    pytest.importorskip("requests")
    import indexnow_submit

    cfg = tmp_path / "bing-webmaster.json"
    cfg.write_text(json.dumps({
        "INDEXNOW_KEY": "config-indexnow-key-1234567890",
        "INDEXNOW_KEY_LOCATION": "https://example.com/config-key.txt",
    }))
    monkeypatch.setattr(indexnow_submit, "BING_CONFIG_PATH", str(cfg))
    monkeypatch.delenv("INDEXNOW_KEY", raising=False)
    monkeypatch.delenv("INDEXNOW_KEY_LOCATION", raising=False)

    assert indexnow_submit.resolve_indexnow_credentials() == (
        "config-indexnow-key-1234567890",
        "https://example.com/config-key.txt",
    )

    monkeypatch.setenv("INDEXNOW_KEY", "env-indexnow-key-1234567890")
    assert indexnow_submit.resolve_indexnow_credentials()[0] == "env-indexnow-key-1234567890"
    assert indexnow_submit.resolve_indexnow_credentials(cli_key="cli-key-1234")[0] == "cli-key-1234"


# ---------------------------------------------------------------------------
# SEC-3 + DEP-4: setup_mcp.py getpass/0600, validate_setup.py pinned check,
#                --api-key deprecation + --api-key-stdin
# ---------------------------------------------------------------------------


def test_setup_mcp_uses_getpass_supports_stdin_and_sets_0600(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.delenv("GOOGLE_AI_API_KEY", raising=False)
    mod = _load_module("banana_setup_mcp_sec", "extensions/banana/scripts/setup_mcp.py")

    # Interactive uses getpass, never input()
    src = (ROOT / "extensions/banana/scripts/setup_mcp.py").read_text(encoding="utf-8")
    assert "getpass.getpass(" in src
    assert 'input("Enter your Google AI API key:' not in src

    monkeypatch.setattr(mod.getpass, "getpass", lambda prompt="": "secret-from-getpass")
    monkeypatch.setattr(sys, "argv", ["setup_mcp.py"])
    mod.main()
    settings = tmp_path / ".claude.json"
    assert json.loads(settings.read_text())["mcpServers"]["nanobanana-mcp"]["env"]["GOOGLE_AI_API_KEY"] == "secret-from-getpass"
    if os.name == "posix":
        assert stat.S_IMODE(settings.stat().st_mode) == 0o600

    # --key-stdin works without deprecation warning
    capsys.readouterr()
    monkeypatch.setattr(sys, "stdin", io.StringIO("secret-from-stdin\n"))
    monkeypatch.setattr(sys, "argv", ["setup_mcp.py", "--key-stdin"])
    mod.main()
    captured = capsys.readouterr()
    assert "deprecated" not in captured.err.lower()
    assert json.loads(settings.read_text())["mcpServers"]["nanobanana-mcp"]["env"]["GOOGLE_AI_API_KEY"] == "secret-from-stdin"

    # --key emits stderr deprecation warning but still functions
    monkeypatch.setattr(sys, "argv", ["setup_mcp.py", "--key", "secret-from-argv"])
    mod.main()
    captured = capsys.readouterr()
    assert "deprecated" in captured.err.lower()
    assert "secret-from-argv" not in captured.err


def test_validate_setup_enforces_pinned_nanobanana_package(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    # Unpinned package should fail with warning
    (tmp_path / ".claude.json").write_text(json.dumps({
        "mcpServers": {
            "nanobanana-mcp": {
                "command": "npx",
                "args": ["-y", "@ycse/nanobanana-mcp"],
                "env": {"GOOGLE_AI_API_KEY": "k", "NANOBANANA_MODEL": "m"},
            }
        }
    }))
    mod = _load_module("banana_validate_sec", "extensions/banana/scripts/validate_setup.py")
    monkeypatch.setattr(sys, "argv", ["validate_setup.py"])
    monkeypatch.setattr(mod.shutil, "which", lambda _: "/usr/bin/npx")
    rc = mod.main()
    out = capsys.readouterr().out
    assert rc == 1
    assert "WARNING: unpinned" in out
    assert "@ycse/nanobanana-mcp@1.1.1" in out

    # Pinned package passes
    (tmp_path / ".claude.json").write_text(json.dumps({
        "mcpServers": {
            "nanobanana-mcp": {
                "command": "npx",
                "args": ["-y", "@ycse/nanobanana-mcp@1.1.1"],
                "env": {"GOOGLE_AI_API_KEY": "k", "NANOBANANA_MODEL": "m"},
            }
        }
    }))
    rc = mod.main()
    out = capsys.readouterr().out
    assert rc == 0
    assert "[PASS] Package is pinned to @ycse/nanobanana-mcp@1.1.1" in out


@pytest.mark.parametrize(
    "rel_path",
    [
        "extensions/banana/scripts/generate.py",
        "extensions/banana/scripts/edit.py",
        "scripts/crux_history.py",
        "scripts/nlp_analyze.py",
        "scripts/pagespeed_check.py",
        "scripts/youtube_search.py",
    ],
)
def test_api_key_scripts_support_stdin_and_warn_on_argv_api_key(rel_path):
    text = (ROOT / rel_path).read_text(encoding="utf-8")
    assert "--api-key-stdin" in text
    assert "deprecated" in text.lower()
    assert "file=sys.stderr" in text


def test_crux_history_accepts_api_key_stdin_and_warns_on_argv(monkeypatch, capsys):
    pytest.importorskip("requests")
    import crux_history

    seen = []
    monkeypatch.setattr(
        crux_history,
        "query_history",
        lambda target, api_key, form_factor=None, weeks=None: seen.append(api_key) or {"target": target, "trends": {}},
    )
    monkeypatch.setattr(sys, "stdin", io.StringIO("stdin-api-key-123\n"))
    monkeypatch.setattr(sys, "argv", ["crux_history.py", "https://example.com", "--api-key-stdin", "--json"])
    crux_history.main()
    captured = capsys.readouterr()
    assert seen[-1] == "stdin-api-key-123"
    assert "deprecated" not in captured.err.lower()

    monkeypatch.setattr(sys, "argv", ["crux_history.py", "https://example.com", "--api-key", "argv-key-456", "--json"])
    crux_history.main()
    captured = capsys.readouterr()
    assert seen[-1] == "argv-key-456"
    assert "deprecated" in captured.err.lower()
    assert "argv-key-456" not in captured.err


# ---------------------------------------------------------------------------
# TI-1 + TI-2 + DEP-3: dataforseo/uninstall.ps1, git clone hints, Node 22+
# ---------------------------------------------------------------------------


def test_dataforseo_uninstall_ps1_uses_sys_argv_and_atomic_replace(tmp_path):
    text = (ROOT / "extensions/dataforseo/uninstall.ps1").read_text(encoding="utf-8")
    assert "r'$settingsFile'" not in text
    assert "settings_path = sys.argv[1]" in text
    assert "tempfile.mkstemp" in text
    assert "os.replace(tmp, settings_path)" in text
    assert "os.unlink(tmp)" in text

    # Extract and execute the embedded single-quoted Python script
    match = re.search(r"@'\n(.*?)\n'@", text, re.DOTALL)
    assert match, "expected single-quoted PowerShell here-string in uninstall.ps1"
    script = tmp_path / "uninstall_writer.py"
    script.write_text(match.group(1), encoding="utf-8")

    # Even a path with quotes/spaces must work cleanly via sys.argv[1]
    settings = tmp_path / "weird 'quote' claude.json"
    settings.write_text(json.dumps({
        "keep": True,
        "mcpServers": {
            # The shape install.ps1 writes; anything else stays (test_extension_ownership.py).
            "dataforseo": {
                "command": "npx",
                "args": ["-y", "dataforseo-mcp-server@2.8.10"],
                "env": {"DATAFORSEO_USERNAME": "u", "DATAFORSEO_PASSWORD": "p", "ENABLED_MODULES": "SERP"},
            },
            "other": {"command": "node"},
        },
    }))
    res = subprocess.run(
        [sys.executable, str(script), str(settings)],
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, res.stderr
    updated = json.loads(settings.read_text(encoding="utf-8"))
    assert updated == {"keep": True, "mcpServers": {"other": {"command": "node"}}}


@pytest.mark.parametrize(
    "rel",
    [
        "extensions/unlighthouse/install.sh",
        "extensions/unlighthouse/install.ps1",
        "extensions/banana/install.sh",
        "extensions/dataforseo/install.sh",
        "extensions/dataforseo/install.ps1",
        "extensions/firecrawl/install.sh",
        "extensions/firecrawl/install.ps1",
    ],
)
def test_extension_installers_enforce_node_22_and_no_pipe_to_shell_hints(rel):
    text = (ROOT / rel).read_text(encoding="utf-8")
    assert "Node 18+" not in text
    assert "Node.js 20+" not in text
    assert "22+" in text
    assert "curl -fsSL" not in text
    assert "irm https://" not in text
    assert "| iex" not in text
    assert "| bash" not in text


# ---------------------------------------------------------------------------
# Wave C3 (Blocker #5): extension uninstallers
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "ext,skill_dir,cfg_file,legacy_keys",
    [
        (
            "bing-webmaster",
            "seo-bing",
            "bing-webmaster.json",
            ("BING_WEBMASTER_API_KEY", "INDEXNOW_KEY", "INDEXNOW_KEY_LOCATION"),
        ),
    ],
)
@pytest.mark.skipif(os.name != "posix", reason="bash uninstaller execution test requires POSIX")
def test_extension_uninstall_sh_removes_config_json_and_legacy_settings(
    tmp_path: Path, ext: str, skill_dir: str, cfg_file: str, legacy_keys: tuple[str, ...]
) -> None:
    uninstaller = ROOT / "extensions" / ext / "uninstall.sh"
    fake_home = tmp_path / f"uninstall_home_{ext}"
    skill_path = fake_home / ".claude" / "skills" / skill_dir
    skill_path.mkdir(parents=True)
    (skill_path / "SKILL.md").write_text("# skill\n", encoding="utf-8")
    # The installer's record: without it the folder counts as the user's own.
    (skill_path / ".claude-seo-manifest").write_text(f"skills/{skill_dir}\n", encoding="utf-8")

    config_dir = fake_home / ".config" / "claude-seo"
    config_dir.mkdir(parents=True)
    cfg_path = config_dir / cfg_file
    cfg_path.write_text(json.dumps({legacy_keys[0]: "secret"}), encoding="utf-8")

    settings_path = fake_home / ".claude" / "settings.json"
    env_map = {k: "legacy-secret" for k in legacy_keys}
    env_map["UNRELATED_KEY"] = "keep-me"
    settings_path.write_text(json.dumps({"env": env_map}), encoding="utf-8")

    env = os.environ.copy()
    env["HOME"] = str(fake_home)
    env.pop("CLAUDE_SEO_PROFILE_DIR", None)

    res = subprocess.run(["bash", str(uninstaller)], capture_output=True, text=True, env=env, timeout=30)
    assert res.returncode == 0, res.stdout + res.stderr
    assert not skill_path.exists()
    assert not cfg_path.exists()
    updated_settings = json.loads(settings_path.read_text(encoding="utf-8"))
    for k in legacy_keys:
        assert k not in updated_settings.get("env", {})
    assert updated_settings["env"]["UNRELATED_KEY"] == "keep-me"

    # Also verify CLAUDE_SEO_PROFILE_DIR override is respected
    custom_dir = tmp_path / f"custom_profile_{ext}"
    custom_dir.mkdir()
    custom_cfg = custom_dir / cfg_file
    custom_cfg.write_text(json.dumps({legacy_keys[0]: "secret2"}), encoding="utf-8")
    env["CLAUDE_SEO_PROFILE_DIR"] = str(custom_dir)
    res2 = subprocess.run(["bash", str(uninstaller)], capture_output=True, text=True, env=env, timeout=30)
    assert res2.returncode == 0, res2.stdout + res2.stderr
    assert not custom_cfg.exists()
