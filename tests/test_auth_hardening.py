"""Wave A security and installer hardening regression tests.

Covers:
- Google OAuth endpoint allowlist enforcement and exception redaction (A2, SEC-5)
- Windows NTFS SID-based icacls before os.replace/Move-Item (A3)
- Bing/IndexNow, Profound, SE Ranking config migration out of settings.json (AG4, SEC-1)
- Profound & SE Ranking auth status scripts (never echoing keys)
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
        ("extensions/ahrefs/install.ps1", "$TempConfigJson"),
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
# AG4 + SEC-1: Bing/IndexNow, Profound, SE Ranking config migration
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "rel,expected_file",
    [
        ("extensions/bing-webmaster/install.sh", "bing-webmaster.json"),
        ("extensions/bing-webmaster/install.ps1", "bing-webmaster.json"),
        ("extensions/profound/install.sh", "profound.json"),
        ("extensions/profound/install.ps1", "profound.json"),
        ("extensions/seranking/install.sh", "seranking.json"),
        ("extensions/seranking/install.ps1", "seranking.json"),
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


def test_profound_install_ps1_rejects_empty_api_key():
    text = (ROOT / "extensions/profound/install.ps1").read_text(encoding="utf-8")
    assert "IsNullOrWhiteSpace($Plain)" in text
    assert 'throw "No key provided."' in text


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


@pytest.mark.parametrize(
    "rel_script,env_var,filename",
    [
        ("extensions/profound/scripts/profound_auth.py", "PROFOUND_API_KEY", "profound.json"),
        ("extensions/seranking/scripts/seranking_auth.py", "SERANKING_API_KEY", "seranking.json"),
    ],
)
def test_extension_auth_status_scripts_never_echo_keys(tmp_path, monkeypatch, capsys, rel_script, env_var, filename):
    mod = _load_module(f"auth_{filename.split('.')[0]}", rel_script)
    secret_env = "SUPER_SECRET_ENV_KEY_98765"
    secret_cfg = "SUPER_SECRET_CFG_KEY_12345"

    monkeypatch.setenv("CLAUDE_SEO_PROFILE_DIR", str(tmp_path))
    monkeypatch.delenv(env_var, raising=False)

    # 1. Unconfigured
    monkeypatch.setattr(sys, "argv", [rel_script, "--status"])
    assert mod.main() == 0
    out = capsys.readouterr().out
    assert json.loads(out) == {"configured": False, "source": "none"}

    # 2. Config file
    cfg_path = tmp_path / filename
    cfg_path.write_text(json.dumps({env_var: secret_cfg}))
    assert mod.main() == 0
    out = capsys.readouterr().out
    assert json.loads(out) == {"configured": True, "source": "config"}
    assert secret_cfg not in out

    # 3. Environment overrides config
    monkeypatch.setenv(env_var, secret_env)
    assert mod.main() == 0
    out = capsys.readouterr().out
    assert json.loads(out) == {"configured": True, "source": "env"}
    assert secret_env not in out
    assert secret_cfg not in out


@pytest.mark.parametrize(
    "rel_script,mod_name",
    [
        ("extensions/profound/scripts/profound_auth.py", "profound_auth_rel"),
        ("extensions/seranking/scripts/seranking_auth.py", "seranking_auth_rel"),
    ],
)
def test_extension_auth_rejects_relative_profile_dir(monkeypatch, rel_script, mod_name):
    mod = _load_module(mod_name, rel_script)
    for bad in ("rel_profile", "./local-creds", "~root/creds"):
        monkeypatch.setenv("CLAUDE_SEO_PROFILE_DIR", bad)
        with pytest.raises(ValueError):
            mod.get_config_path()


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
        lambda target, api_key, form_factor=None: seen.append(api_key) or {"target": target, "trends": {}},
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
        "mcpServers": {"dataforseo": {"command": "npx"}, "other": {"command": "node"}},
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
        "extensions/ahrefs/install.sh",
        "extensions/ahrefs/install.ps1",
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
# Wave C3 (Blocker #5): runtime MANUAL_EXTENSION_SKILLS, installers & uninstallers
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "ext,skill_dir,script_name",
    [
        ("profound", "seo-profound", "profound_auth.py"),
        ("seranking", "seo-seranking", "seranking_auth.py"),
    ],
)
def test_runtime_resolves_profound_and_seranking_in_plugin_and_manual_layouts(
    tmp_path: Path, ext: str, skill_dir: str, script_name: str
) -> None:
    runtime = _load_module("claude_seo_runtime_c3", "scripts/runtime.py")
    assert runtime.MANUAL_EXTENSION_SKILLS[ext] == skill_dir

    # 1. Plugin layout (real repository root)
    resolved_plugin = runtime._resolve_script(ROOT, script_name, ext)
    assert resolved_plugin == (ROOT / "extensions" / ext / "scripts" / script_name).resolve()

    # 2. Manual layout via MANUAL_EXTENSION_SKILLS fallback
    manual_root = tmp_path / "skills" / "seo"
    manual_root.mkdir(parents=True)
    manual_scripts = tmp_path / "skills" / skill_dir / "scripts"
    manual_scripts.mkdir(parents=True)
    target = manual_scripts / script_name
    target.write_text("print('ok')\n", encoding="utf-8")

    resolved_manual = runtime._resolve_script(manual_root, script_name, ext)
    assert resolved_manual == target.resolve()


@pytest.mark.parametrize(
    "ext,skill_dir,auth_script,cfg_file,env_key",
    [
        ("profound", "seo-profound", "profound_auth.py", "profound.json", "PROFOUND_API_KEY"),
        ("seranking", "seo-seranking", "seranking_auth.py", "seranking.json", "SERANKING_API_KEY"),
    ],
)
@pytest.mark.skipif(os.name != "posix", reason="bash installer execution test requires POSIX")
def test_profound_and_seranking_install_sh_support_plugin_and_manual_modes(
    tmp_path: Path, ext: str, skill_dir: str, auth_script: str, cfg_file: str, env_key: str
) -> None:
    installer = ROOT / "extensions" / ext / "install.sh"

    # 1. Plugin mode: NO ~/.claude/skills/seo; must NOT hard-fail, stores key 0600,
    #    and installs personal skill rewritten to the detected plugin root because
    #    neither seo-profound nor seo-seranking is mirrored into top-level skills/.
    #    v2.7.1: the installed plugin (newest cache version, compared numerically)
    #    wins over the checkout the installer runs from. The old assertion expected
    #    the checkout path, which gave plugin users a skill pointing at a clone
    #    with no runtime.
    plugin_home = tmp_path / f"plugin_home_{ext}"
    plugin_home.mkdir()
    cache = plugin_home / ".claude" / "plugins" / "cache" / "some-marketplace" / "claude-seo"
    for version in ("2.9.0", "2.10.0"):
        (cache / version / "skills" / "seo").mkdir(parents=True)
    env_plugin = os.environ.copy()
    env_plugin["HOME"] = str(plugin_home)
    env_plugin.pop("CLAUDE_SEO_PROFILE_DIR", None)
    env_plugin.pop("CLAUDE_PLUGIN_ROOT", None)

    res_plugin = subprocess.run(
        ["bash", str(installer)],
        input=f"test-{ext}-plugin-key\n",
        text=True,
        capture_output=True,
        env=env_plugin,
        timeout=30,
    )
    assert res_plugin.returncode == 0, res_plugin.stdout + res_plugin.stderr
    cfg_plugin = plugin_home / ".config" / "claude-seo" / cfg_file
    assert cfg_plugin.is_file()
    assert stat.S_IMODE(cfg_plugin.stat().st_mode) == 0o600
    assert json.loads(cfg_plugin.read_text(encoding="utf-8"))[env_key] == f"test-{ext}-plugin-key"
    plugin_skill = plugin_home / ".claude" / "skills" / skill_dir / "SKILL.md"
    assert plugin_skill.is_file()
    plugin_skill_text = plugin_skill.read_text(encoding="utf-8")
    assert "${CLAUDE_PLUGIN_ROOT}" not in plugin_skill_text
    assert f'"{cache / "2.10.0"}/scripts/claude-seo"' in plugin_skill_text
    assert str(ROOT) not in plugin_skill_text
    plugin_scripts = plugin_home / ".claude" / "skills" / skill_dir / "scripts"
    assert (plugin_scripts / auth_script).is_file()
    assert (plugin_scripts / auth_script.replace("_auth.py", "_api.py")).is_file()

    # 2. Manual mode: ~/.claude/skills/seo exists; rewrites ${CLAUDE_PLUGIN_ROOT} and copies auth script.
    manual_home = tmp_path / f"manual_home_{ext}"
    (manual_home / ".claude" / "skills" / "seo").mkdir(parents=True)
    env_manual = os.environ.copy()
    env_manual["HOME"] = str(manual_home)
    env_manual.pop("CLAUDE_SEO_PROFILE_DIR", None)
    env_manual.pop("CLAUDE_PLUGIN_ROOT", None)

    res_manual = subprocess.run(
        ["bash", str(installer)],
        input=f"test-{ext}-manual-key\n",
        text=True,
        capture_output=True,
        env=env_manual,
        timeout=30,
    )
    assert res_manual.returncode == 0, res_manual.stdout + res_manual.stderr

    installed_skill = manual_home / ".claude" / "skills" / skill_dir / "SKILL.md"
    assert installed_skill.is_file()
    skill_text = installed_skill.read_text(encoding="utf-8")
    assert "${CLAUDE_PLUGIN_ROOT}" not in skill_text
    assert '"$HOME/.claude/skills/seo/scripts/claude-seo"' in skill_text

    manual_auth = manual_home / ".claude" / "skills" / skill_dir / "scripts" / auth_script
    ext_auth = manual_home / ".claude" / "skills" / "seo" / "extensions" / ext / "scripts" / auth_script
    assert manual_auth.is_file()
    assert ext_auth.is_file()
    assert manual_auth.with_name(auth_script.replace("_auth.py", "_api.py")).is_file()
    assert ext_auth.with_name(auth_script.replace("_auth.py", "_api.py")).is_file()

    cfg_manual = manual_home / ".config" / "claude-seo" / cfg_file
    assert cfg_manual.is_file()
    assert json.loads(cfg_manual.read_text(encoding="utf-8"))[env_key] == f"test-{ext}-manual-key"


@pytest.mark.parametrize(
    "ext,skill_dir,auth_script",
    [
        ("profound", "seo-profound", "profound_auth.py"),
        ("seranking", "seo-seranking", "seranking_auth.py"),
    ],
)
def test_profound_and_seranking_install_ps1_support_plugin_rewrite_and_auth_copy(
    ext: str, skill_dir: str, auth_script: str
) -> None:
    text = (ROOT / "extensions" / ext / "install.ps1").read_text(encoding="utf-8")
    assert '$InstallMode = "plugin"' in text
    assert '$InstallMode = "manual"' in text
    assert '"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo"' in text
    assert '"$HOME/.claude/skills/seo/scripts/claude-seo"' in text
    assert "$PluginLauncher" in text
    assert '"/scripts/claude-seo"' in text
    assert f"scripts/{auth_script}" in text
    assert f"seo/extensions/{ext}/scripts" in text
    assert skill_dir in text
    assert "WindowsIdentity]::GetCurrent().User.Value" in text
    assert "icacls" in text


@pytest.mark.parametrize(
    "ext,skill_dir,cfg_file,legacy_keys",
    [
        ("profound", "seo-profound", "profound.json", ("PROFOUND_API_KEY",)),
        ("seranking", "seo-seranking", "seranking.json", ("SERANKING_API_KEY",)),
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
