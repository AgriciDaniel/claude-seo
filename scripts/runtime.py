#!/usr/bin/env python3
"""Cross-platform runtime for Claude SEO's bundled Python scripts.

This module deliberately uses only the Python standard library. It is launched
by the sibling ``scripts/claude-seo`` launcher under a base Python, then
dispatches work through the managed virtual environment created by ``setup``.
Skills, agents, and hooks invoke that launcher as
``"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo"``; the repository keeps no
top-level ``bin/`` directory because hosted marketplaces reject one.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

RUNTIME_SCHEMA = 1
# Supported interpreter range. scripts/claude-seo and install.ps1 repeat these
# bounds, and tests/test_python_range.py keeps every copy in step. 3.15 waits
# on google-ads, whose wheels declare Python < 3.15.
MIN_PYTHON = (3, 11)
MAX_PYTHON = (3, 14)
LOCK_STALE_SECONDS = 30 * 60
SCRIPT_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*\.py$")
EXTENSION_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
MANUAL_EXTENSION_SKILLS = {
    "banana": "seo-image-gen",
    "profound": "seo-profound",
    "seranking": "seo-seranking",
}
ALLOWED_CORE_SCRIPTS = frozenset(
    {
        "agent_ux_check.py", "agentic_check.py", "agentic_fix.py", "analyze_visual.py", "backlinks_auth.py",
        "bing_webmaster.py", "capture_screenshot.py", "commoncrawl_graph.py",
        "content_humanize.py", "content_quality.py", "content_verify.py",
        "crawl_site.py", "crux_history.py", "dataforseo_costs.py", "dataforseo_merchant.py",
        "dataforseo_normalize.py", "domain_history.py", "drift_baseline.py",
        "drift_compare.py", "drift_history.py", "drift_report.py", "fetch_page.py",
        "ga4_report.py", "gbp_deprecation_lint.py", "google_auth.py",
        "google_report.py", "gsc_inspect.py", "gsc_query.py", "indexing_notify.py",
        "indexnow_submit.py", "iptc_ai_label.py", "keyword_discover.py", "keyword_planner.py",
        "keywordseverywhere_api.py",
        "lcp_subparts.py", "lighthouse_agentic.py", "matomo_auth.py", "matomo_report.py", "metadata_template.py",
        "moz_api.py", "nlp_analyze.py", "page_checks.py", "pagespeed_check.py",
        "parasite_risk.py", "parse_html.py", "preload_check.py", "render_page.py",
        "portability_check.py", "consistency_check.py",
        "schema_ecommerce_validate.py", "schema_generate.py", "seo_updates.py",
        "shopify_crawl.py", "shopify_env.py",
        "sitemap_discovery.py", "sync_flow.py", "transport_check.py", "ucp_check.py",
        "unlighthouse_run.py",
        "url_safety.py", "validate_audit_data.py", "validate_backlink_report.py", "verify_backlinks.py",
        "youtube_search.py",
    }
)
REDACTIONS = (
    (re.compile(r"(?i)(https?://[^\s:/]+:)[^@\s]+@"), r"\1<redacted>@"),
    (re.compile(r"(?i)(https?://[^\s?]+\?)[^\s]+"), r"\1<redacted>"),
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "<redacted-email>"),
    (re.compile(r"(?i)(token|password|secret|api[_-]?key)([=:\s]+)[^\s]+"), r"\1\2<redacted>"),
)


def _configure_utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            reconfigure(encoding="utf-8", errors="replace")


def _root() -> Path:
    return Path(__file__).resolve().parent.parent


def _plugin_version(root: Path) -> str:
    for manifest in (root / ".claude-plugin" / "plugin.json", root / "runtime-plugin.json"):
        try:
            value = json.loads(manifest.read_text(encoding="utf-8")).get("version")
            if isinstance(value, str):
                return value
        except (OSError, ValueError):
            pass
    metadata = root / "pyproject.toml"
    try:
        match = re.search(r'(?m)^version\s*=\s*"([^"]+)"', metadata.read_text(encoding="utf-8"))
        if match:
            return match.group(1)
    except OSError:
        pass
    return "unknown"


def _requirements_hash(root: Path) -> str:
    try:
        content = (root / "requirements.txt").read_bytes()
    except OSError:
        return "missing"
    return hashlib.sha256(content).hexdigest()


def _own_plugin_data() -> str | None:
    """Return CLAUDE_PLUGIN_DATA only when Claude Code scoped it to this plugin.

    Claude Code names a plugin's data directory after its id, ``claude-seo@<marketplace>``
    with other characters replaced by ``-``. Another plugin's SessionStart hook can export its
    own directory to every shell of the session (openai/codex-plugin-cc#562); that value is
    ignored so the runtime is not installed into the other plugin's data.
    """
    raw = os.environ.get("CLAUDE_PLUGIN_DATA")
    if not raw:
        return None
    name = Path(raw).name
    return raw if name == "claude-seo" or name.startswith("claude-seo-") else None


# What ``setup`` writes into its data directory. Used only to recognise a runtime
# that an older claude-seo left in another plugin's data directory (issue #578).
_RUNTIME_ENTRIES = (".venv", ".venv.previous", "ms-playwright", "runtime-state.json", ".runtime-state.next", ".setup.lock")
_STATE_MAX_BYTES = 64 * 1024


def _looks_like_runtime_state(path: Path) -> bool:
    """True when ``path`` is a runtime-state.json that this runtime's setup wrote."""
    try:
        if not path.is_file() or path.stat().st_size > _STATE_MAX_BYTES:
            return False
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(value, dict):
        return False
    digest = value.get("requirements_sha256")
    python = value.get("python")
    return (
        isinstance(value.get("runtime_schema"), int)
        and isinstance(digest, str)
        and (digest == "missing" or re.fullmatch(r"[0-9a-f]{64}", digest) is not None)
        and isinstance(python, str)
        and re.fullmatch(r"\d+\.\d+", python) is not None
        and "plugin_version" in value
    )


def _leftover_runtime(data_dir: Path) -> tuple[Path, list[str]] | None:
    """Find a runtime an older claude-seo installed into another plugin's data directory.

    Before the fix for issue #578 the runtime trusted any CLAUDE_PLUGIN_DATA, so
    ``setup`` could put its .venv and Chromium (about 1.3 GB) in, for example, the
    Codex plugin's directory. That directory is now ignored, and nothing used the
    copy left there. Returns the directory and the claude-seo entries found in it,
    or None. It only reads: the directory belongs to the other plugin and is never
    changed from here.
    """
    raw = os.environ.get("CLAUDE_PLUGIN_DATA")
    if not raw or _own_plugin_data():
        return None
    try:
        foreign = Path(raw).expanduser().resolve()
        if foreign == data_dir.resolve():
            return None  # CLAUDE_SEO_DATA_DIR points here on purpose: it is in use.
        if not _looks_like_runtime_state(foreign / "runtime-state.json"):
            return None
        entries = [name for name in _RUNTIME_ENTRIES if (foreign / name).exists()]
        entries += sorted(child.name for child in foreign.glob(".venv.next-*"))
    except (OSError, RuntimeError):
        return None
    return foreign, entries


def _display_path(path: Path) -> str:
    """Show ``path`` with the home directory as ``~``, or in full when it lies outside home."""
    try:
        return str(Path("~") / path.relative_to(Path.home().resolve()))
    except (RuntimeError, ValueError):
        return str(path)


def _leftover_notice(status: dict[str, Any]) -> str | None:
    """Build the one-line leftover runtime notice from ``_status()``, or None when nothing was found."""
    found = status.get("leftover_runtime")
    if not found:
        return None
    foreign, entries = found
    return (
        f"Claude SEO: {_display_path(foreign)} holds a runtime left by an older Claude SEO "
        f"({', '.join(entries)}). Claude SEO no longer uses it; you can delete those entries by hand "
        "to free the space. Leave the directory itself, it belongs to another plugin."
    )


def _print_leftover_notice(status: dict[str, Any]) -> None:
    """Print the leftover runtime notice on stderr, so JSON on stdout stays clean."""
    notice = _leftover_notice(status)
    if notice:
        print(notice, file=sys.stderr, flush=True)


def _is_plugin(root: Path) -> bool:
    if _own_plugin_data() or os.environ.get("CLAUDE_PLUGIN_ROOT"):
        return True
    return (root / ".claude-plugin" / "plugin.json").is_file() and not (root / ".git").exists()


def _configured_data_dir(raw: str) -> Path:
    """Resolve a configured data directory and reject destructive broad roots."""
    candidate = Path(raw).expanduser().resolve()
    filesystem_root = Path(candidate.anchor).resolve()
    try:
        user_home = Path.home().resolve()
    except RuntimeError:
        user_home = None
    if candidate == filesystem_root or candidate == user_home:
        raise ValueError("runtime data directory must be a dedicated subdirectory")
    return candidate


def _data_dir(root: Path) -> tuple[Path, str]:
    override = os.environ.get("CLAUDE_SEO_DATA_DIR")
    if override:
        return _configured_data_dir(override), "override"
    plugin_data = _own_plugin_data()
    if plugin_data:
        return _configured_data_dir(plugin_data), "plugin"
    if _is_plugin(root):
        if sys.platform == "win32":
            base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        elif sys.platform == "darwin":
            base = Path.home() / "Library" / "Application Support"
        else:
            base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
        return (base / "claude-seo").resolve(), "plugin-fallback"
    return root, "manual"


def _venv_python(venv: Path) -> Path:
    return venv / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


def _state_path(data_dir: Path) -> Path:
    return data_dir / "runtime-state.json"


def _load_state(data_dir: Path) -> dict[str, Any]:
    try:
        value = json.loads(_state_path(data_dir).read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def _expected(root: Path) -> dict[str, Any]:
    return {
        "runtime_schema": RUNTIME_SCHEMA,
        "plugin_version": _plugin_version(root),
        "requirements_sha256": _requirements_hash(root),
        "python": f"{sys.version_info.major}.{sys.version_info.minor}",
    }


def _python_supported() -> bool:
    return MIN_PYTHON <= sys.version_info[:2] <= MAX_PYTHON


def _python_range_message() -> str:
    found = f"{sys.version_info.major}.{sys.version_info.minor}"
    return (
        f"Claude SEO needs Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]} to "
        f"{MAX_PYTHON[0]}.{MAX_PYTHON[1]}. Found {found} ({sys.executable}). "
        "Install a supported Python or set CLAUDE_SEO_PYTHON."
    )


def _status(root: Path) -> dict[str, Any]:
    data_dir, mode = _data_dir(root)
    venv = data_dir / ".venv"
    python = _venv_python(venv)
    state = _load_state(data_dir)
    expected = _expected(root)
    reasons: list[str] = []
    if not _python_supported():
        reasons.append(f"python {expected['python']} is outside the supported range")
    if not python.is_file():
        reasons.append("managed environment is missing")
    for key in ("runtime_schema", "requirements_sha256", "python"):
        if state.get(key) != expected[key]:
            reasons.append(f"{key} changed")
    browser_dir = data_dir / "ms-playwright"
    try:
        browser_installed = browser_dir.is_dir() and any(
            child.name.startswith(("chromium-", "chromium_headless_shell-"))
            for child in browser_dir.iterdir()
        )
    except OSError:
        browser_installed = False
    return {
        "ready": not reasons,
        "mode": mode,
        "python_version": expected["python"],
        "plugin_version": expected["plugin_version"],
        "browser_ready": bool(state.get("browser_ready")) and browser_installed,
        "reasons": reasons,
        "data_dir": data_dir,
        "venv": venv,
        "python_path": python,
        "state": state,
        "expected": expected,
        "leftover_runtime": _leftover_runtime(data_dir),
    }


# dyld's own default fallback list. Setting DYLD_FALLBACK_LIBRARY_PATH
# replaces it, so it is kept at the end.
_DYLD_DEFAULT_FALLBACK = ("~/lib", "/usr/local/lib", "/usr/lib")
# Homebrew prefixes (Apple silicon, Intel). WeasyPrint dlopens Pango, GObject
# and HarfBuzz by bare name, and Homebrew's lib directory is not on dyld's
# search path.
_HOMEBREW_LIB_DIRS = ("/opt/homebrew/lib", "/usr/local/lib")


def _darwin_library_fallback(current: str | None) -> str | None:
    """Return a DYLD_FALLBACK_LIBRARY_PATH that also covers Homebrew.

    The launcher runs through /usr/bin/env bash, which SIP protects, so any
    DYLD_* variable the user exported is stripped before Python starts. The
    PDF report then fails to load WeasyPrint even with Pango installed.
    Returns None when nothing needs to change.
    """
    existing = [part for part in (current or "").split(":") if part]
    base = existing or [os.path.expanduser(p) for p in _DYLD_DEFAULT_FALLBACK]
    extra = [d for d in _HOMEBREW_LIB_DIRS if os.path.isdir(d) and d not in base]
    if not extra:
        return None
    return ":".join(extra + base)


def _safe_env(status: dict[str, Any]) -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PLAYWRIGHT_BROWSERS_PATH"] = str(status["data_dir"] / "ms-playwright")
    if sys.platform == "darwin":
        fallback = _darwin_library_fallback(env.get("DYLD_FALLBACK_LIBRARY_PATH"))
        if fallback:
            env["DYLD_FALLBACK_LIBRARY_PATH"] = fallback
    return env


def _home_pattern(home: str) -> re.Pattern[str]:
    # Child output quotes paths in repr form (doubled or quadrupled separators
    # once nested) and Windows tools mix drive-letter case, so match the home
    # directory by its segments rather than by the exact string.
    parts = [re.escape(part) for part in re.split(r"[\\/]+", home) if part]
    if not parts:
        # A root home directory would otherwise redact every path separator.
        return re.compile(r"(?!x)x")
    pattern = r"[\\/]+".join(parts)
    if home[:1] in ("\\", "/"):
        pattern = r"[\\/]+" + pattern
    return re.compile(pattern, re.IGNORECASE)


def _redact(text: str) -> str:
    try:
        home = str(Path.home())
        if home:
            text = _home_pattern(home).sub("<home>", text)
    except RuntimeError:
        pass
    for pattern, replacement in REDACTIONS:
        text = pattern.sub(replacement, text)
    return text


def _tail(text: str, limit: int = 30, width: int = 400) -> str:
    lines = [line.rstrip()[:width] for line in text.splitlines() if line.strip()]
    return "\n".join(f"  {line}" for line in lines[-limit:])


def _run_checked(
    argv: list[str], *, env: dict[str, str], stage: str
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(argv, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode:
        # The child's own diagnostics (pip's OSError, a missing ensurepip,
        # a proxy rejection) are the only thing that makes the failure
        # actionable; the exit code alone is not.
        detail = _tail(result.stderr or result.stdout)
        message = f"{stage} failed with exit code {result.returncode}"
        raise RuntimeError(f"{message}\n{detail}" if detail else message)
    return result


class SetupLock:
    def __init__(self, path: Path):
        self.path = path

    def __enter__(self) -> "SetupLock":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with self.path.open("x", encoding="utf-8") as handle:
                handle.write(f"{os.getpid()}\n{int(time.time())}\n")
        except FileExistsError:
            try:
                age = time.time() - self.path.stat().st_mtime
            except OSError:
                age = 0
            if age <= LOCK_STALE_SECONDS:
                raise RuntimeError("another Claude SEO setup is already running")
            self.path.unlink(missing_ok=True)
            with self.path.open("x", encoding="utf-8") as handle:
                handle.write(f"{os.getpid()}\n{int(time.time())}\n")
        return self

    def __exit__(self, *_: object) -> None:
        self.path.unlink(missing_ok=True)


def _replace_with_retry(source: Path, target: Path, attempts: int = 8) -> None:
    """Swap a directory into place, tolerating Windows handle-release lag.

    Right after pip or Playwright writes a venv, Windows (often Defender) can
    hold handles in it briefly, so the rename fails with WinError 5 and then
    succeeds about a second later.
    """
    for attempt in range(attempts):
        try:
            source.replace(target)
            return
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(0.25 * (attempt + 1))


def command_setup(args: argparse.Namespace) -> int:
    if not _python_supported():
        print(_python_range_message(), file=sys.stderr)
        return 2
    root = _root()
    status = _status(root)
    _print_leftover_notice(status)
    data_dir: Path = status["data_dir"]
    final_venv: Path = status["venv"]
    staged = data_dir / f".venv.next-{os.getpid()}"
    backup = data_dir / ".venv.previous"
    temp_state = data_dir / ".runtime-state.next"
    shutil.rmtree(staged, ignore_errors=True)
    env = _safe_env(status)
    browser_ready = False
    previous_moved = False
    swapped = False
    committed = False
    had_previous = final_venv.exists()
    try:
        with SetupLock(data_dir / ".setup.lock"):
            print("Creating isolated Claude SEO environment...", flush=True)
            # venv bootstraps pip itself but discards ensurepip's output, so a
            # failing bootstrap would surface only as "ensurepip returned 1".
            # Running it as its own stage keeps pip's diagnostics visible.
            _run_checked(
                [sys.executable, "-m", "venv", "--without-pip", str(staged)],
                env=env,
                stage="virtual environment creation",
            )
            staged_python = _venv_python(staged)
            _run_checked(
                [str(staged_python), "-m", "ensurepip", "--upgrade", "--default-pip"],
                env=env,
                stage="pip bootstrap",
            )
            _run_checked(
                [str(staged_python), "-m", "pip", "install", "--disable-pip-version-check", "-r", str(root / "requirements.txt")],
                env=env,
                stage="dependency installation",
            )
            if not args.skip_browser:
                try:
                    _run_checked(
                        [str(staged_python), "-m", "playwright", "install", "chromium"],
                        env=env,
                        stage="Chromium installation",
                    )
                    browser_ready = True
                except RuntimeError as exc:
                    print(f"Browser setup incomplete: {_redact(str(exc))}", file=sys.stderr)
            _run_checked(
                [
                    str(staged_python),
                    "-c",
                    "import bs4, lxml, lxml_html_clean, playwright, requests, trafilatura",
                ],
                env=env,
                stage="runtime import validation",
            )
            shutil.rmtree(backup, ignore_errors=True)
            if final_venv.exists():
                _replace_with_retry(final_venv, backup)
                previous_moved = True
            _replace_with_retry(staged, final_venv)
            swapped = True
            state = dict(status["expected"])
            state["browser_ready"] = browser_ready
            temp_state.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            temp_state.replace(_state_path(data_dir))
            committed = True
            shutil.rmtree(backup, ignore_errors=True)
    except (OSError, RuntimeError) as exc:
        shutil.rmtree(staged, ignore_errors=True)
        temp_state.unlink(missing_ok=True)
        if not committed:
            if swapped:
                shutil.rmtree(final_venv, ignore_errors=True)
            if previous_moved and had_previous and backup.exists():
                _replace_with_retry(backup, final_venv)
        print(f"Claude SEO setup failed: {_redact(str(exc))}", file=sys.stderr)
        return 1
    if browser_ready or args.skip_browser:
        print("Claude SEO runtime is ready.")
        return 0
    print("Core runtime is ready, but Chromium is unavailable. Run setup again to enable rendered-page features.", file=sys.stderr)
    return 10


def _resolve_script(root: Path, name: str, extension: str | None) -> Path:
    if not SCRIPT_NAME_RE.fullmatch(name):
        raise ValueError("script must be a bundled Python script basename")
    if extension:
        if not EXTENSION_NAME_RE.fullmatch(extension):
            raise ValueError("invalid extension name")
        scripts_dir = root / "extensions" / extension / "scripts"
        if not scripts_dir.is_dir() and extension in MANUAL_EXTENSION_SKILLS:
            scripts_dir = root.parent / MANUAL_EXTENSION_SKILLS[extension] / "scripts"
    else:
        if name not in ALLOWED_CORE_SCRIPTS:
            raise ValueError("script is not in the bundled runtime allowlist")
        scripts_dir = root / "scripts"
    candidate = (scripts_dir / name).resolve()
    scripts_root = scripts_dir.resolve()
    if candidate.parent != scripts_root or not candidate.is_file() or candidate == Path(__file__).resolve():
        raise ValueError("script is not in the bundled runtime allowlist")
    return candidate


def command_run(args: argparse.Namespace) -> int:
    root = _root()
    try:
        script = _resolve_script(root, args.script, args.extension)
    except ValueError as exc:
        print(f"Claude SEO runtime: {exc}", file=sys.stderr)
        return 2
    status = _status(root)
    if not status["ready"]:
        print("Claude SEO runtime is not ready. Run `/seo setup` and retry.", file=sys.stderr)
        _print_leftover_notice(status)
        return 3
    result = subprocess.run(
        [str(status["python_path"]), str(script), *args.script_args],
        env=_safe_env(status),
    )
    if result.returncode < 0:
        os.kill(os.getpid(), -result.returncode)
        return 128 + (-result.returncode)
    return result.returncode


def command_doctor(args: argparse.Namespace) -> int:
    status = _status(_root())
    public = {
        "ready": status["ready"],
        "mode": status["mode"],
        "plugin_version": status["plugin_version"],
        "python_version": status["python_version"],
        "browser_ready": status["browser_ready"],
        "reasons": status["reasons"],
    }
    if status["leftover_runtime"]:
        # A flag only: the JSON stays free of paths, and the notice on stderr names the directory.
        public["leftover_runtime"] = True
    _print_leftover_notice(status)
    if args.json:
        print(json.dumps(public, indent=2, sort_keys=True))
    else:
        print(f"Runtime: {'ready' if public['ready'] else 'setup required'}")
        print(f"Install mode: {public['mode']}")
        print(f"Python: {public['python_version']}")
        print(f"Chromium: {'ready' if public['browser_ready'] else 'not installed'}")
        for reason in public["reasons"]:
            print(f"Reason: {reason}")
    return 0 if status["ready"] else 3


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="claude-seo", description="Claude SEO managed Python runtime")
    sub = parser.add_subparsers(dest="command", required=True)
    setup = sub.add_parser("setup", help="create or refresh the isolated runtime")
    setup.add_argument("--skip-browser", action="store_true")
    setup.set_defaults(func=command_setup)
    doctor = sub.add_parser("doctor", help="check runtime readiness without changing it")
    doctor.add_argument("--json", action="store_true")
    doctor.set_defaults(func=command_doctor)
    run = sub.add_parser("run", help="run one bundled Python script")
    run.add_argument("--extension")
    run.add_argument("script")
    run.add_argument("script_args", nargs=argparse.REMAINDER)
    run.set_defaults(func=command_run)
    return parser


def main(argv: list[str] | None = None) -> int:
    _configure_utf8()
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args))
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"Claude SEO runtime failed: {_redact(str(exc))}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
