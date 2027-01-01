#!/usr/bin/env python3
"""Cross-platform runtime for Claude SEO's bundled Python scripts.

This module deliberately uses only the Python standard library. It is launched
by the sibling ``scripts/claude-seo`` launcher under a base Python, then
dispatches work through the managed virtual environment created by ``setup``.
Skills, agents, and hooks invoke that launcher as
``"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo"``; the repository keeps no
top-level ``bin/`` directory because hosted marketplaces reject one.

Exit codes: 0 success; 1 setup failed and the previous environment was kept;
2 usage error, unsupported Python or unknown script; 3 setup is required;
10 setup finished without Chromium. ``run`` passes on the script's own code.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

PLUGIN_NAME = "claude-seo"
RUNTIME_SCHEMA = 1
# Supported interpreter range. scripts/claude-seo and install.ps1 repeat these
# bounds, and tests/test_python_range.py keeps every copy in step. 3.15 waits
# on google-ads, whose wheels declare Python < 3.15.
MIN_PYTHON = (3, 11)
MAX_PYTHON = (3, 14)
LOCK_STALE_SECONDS = 30 * 60
# For `python -m` and `python -c`: without -I Python imports from the current
# folder first, and setup is started in the user's project. -I also ignores
# PYTHONUTF8, so UTF-8 mode is set here.
ISOLATED = ("-I", "-X", "utf8")
SCRIPT_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*\.py$")
EXTENSION_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
MANUAL_EXTENSION_SKILLS = {
    "banana": "seo-image-gen",
}
ALLOWED_CORE_SCRIPTS = frozenset(
    {
        "audit_score.py", "agent_ux_check.py", "agentic_check.py", "agentic_fix.py", "backlinks_auth.py",
        "bing_webmaster.py", "capture_screenshot.py", "commoncrawl_graph.py",
        "content_humanize.py", "content_quality.py", "content_verify.py",
        "crawl_site.py", "crux_history.py", "dataforseo_costs.py", "dataforseo_merchant.py",
        "dataforseo_normalize.py", "drift_baseline.py",
        "drift_compare.py", "drift_history.py", "drift_report.py", "fetch_page.py",
        "ga4_report.py", "gbp_deprecation_lint.py", "geo_grid.py", "google_auth.py",
        "google_report.py", "gsc_inspect.py", "gsc_query.py", "indexing_notify.py",
        "image_duplicates.py", "indexnow_submit.py", "iptc_ai_label.py", "keyword_discover.py", "keyword_planner.py",
        "lcp_subparts.py", "lighthouse_agentic.py", "matomo_auth.py", "matomo_report.py", "metadata_template.py",
        "nlp_analyze.py", "page_checks.py", "pagespeed_check.py",
        "parse_html.py", "preload_check.py", "product_matrix.py", "publish_pr.py", "render_page.py",
        "portability_check.py", "consistency_check.py",
        "schema_ecommerce_validate.py", "schema_generate.py", "seo_updates.py", "serp_overlap.py",
        "shopify_crawl.py", "shopify_env.py",
        "sitemap_discovery.py", "transport_check.py", "ucp_check.py",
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
            data = json.loads(manifest.read_text(encoding="utf-8"))
            value = data.get("version") if isinstance(data, dict) else None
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


def _plugin_data_env() -> tuple[str | None, Path | None]:
    """Split CLAUDE_PLUGIN_DATA into (our folder, another plugin's folder).

    Another plugin can export its own value into the shell that starts this
    script. Claude Code names the folder ``<plugin>-<marketplace>``, so only
    ``claude-seo`` and ``claude-seo-*`` are ours. The name is read before
    symlinks are resolved, because a user may keep the folder on another disk.
    """
    raw = os.environ.get("CLAUDE_PLUGIN_DATA")
    if not raw:
        return None, None
    path = Path(raw)
    if path.name == PLUGIN_NAME or path.name.startswith(f"{PLUGIN_NAME}-"):
        return raw, None
    return None, path


def _is_plugin(root: Path) -> bool:
    if _plugin_data_env()[0]:
        return True
    # CLAUDE_PLUGIN_ROOT can belong to another plugin as well.
    plugin_root = os.environ.get("CLAUDE_PLUGIN_ROOT")
    if plugin_root and Path(plugin_root).resolve() == root.resolve():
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
    plugin_data = _plugin_data_env()[0]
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


def _leftover_runtime(folder: Path) -> list[Path]:
    """List what an older Claude SEO setup wrote into another plugin's folder.

    Read-only. The state file identifies the runtime as ours; without it
    nothing is reported, because the files may belong to that plugin.
    """
    if not {"runtime_schema", "plugin_version", "requirements_sha256"} <= _load_state(folder).keys():
        return []
    names = (".venv", ".venv.previous", "ms-playwright", "runtime-state.json")
    return [folder / name for name in names if (folder / name).exists()]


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
    foreign_data = _plugin_data_env()[1]
    leftover: list[Path] = []
    if foreign_data and foreign_data.expanduser().resolve() != data_dir:
        leftover = _leftover_runtime(foreign_data.expanduser())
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
        "foreign_data": foreign_data,
        "leftover": leftover,
    }


def _print_data_notice(status: dict[str, Any]) -> None:
    """Say on stderr that another plugin's data folder was ignored.

    Printed by setup, doctor and a blocked run. A run that works stays quiet:
    the notice would be repeated for every script and mixed into its output.
    """
    foreign = status["foreign_data"]
    lines: list[str] = []
    if foreign and status["mode"] != "override":
        lines.append(
            f"Claude SEO notice: CLAUDE_PLUGIN_DATA names another plugin's folder ({foreign.name!r}). "
            "It is ignored; Claude SEO uses its own folder."
        )
    if status["leftover"]:
        lines += [
            f"Claude SEO notice: an earlier Claude SEO setup left its runtime in {foreign.name!r}. Nothing was deleted.",
            "To clean up by hand (agents: tell the user, do not delete these files yourself):",
            "  1. Run `/seo setup`, then check that `/seo doctor` reports ready.",
            "  2. Close other sessions that use Claude SEO.",
            "  3. Check that the other plugin does not use these items, then delete only them, not the folder:",
            *(f"     {_display_path(path)}" for path in status["leftover"]),
        ]
    if lines:
        print("\n".join(lines), file=sys.stderr)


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


def _display_path(path: Path) -> str:
    """Path for the user, with the home folder written as ``~``."""
    try:
        return f"~/{path.relative_to(Path.home()).as_posix()}"
    except (RuntimeError, ValueError):
        return str(path)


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
        self.token = f"{os.getpid()}\n{secrets.token_hex(16)}\n"

    def _create(self) -> None:
        with self.path.open("x", encoding="utf-8") as handle:
            handle.write(self.token)

    def __enter__(self) -> "SetupLock":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._create()
        except FileExistsError:
            try:
                age = time.time() - self.path.stat().st_mtime
            except OSError:
                age = 0
            if age <= LOCK_STALE_SECONDS:
                raise RuntimeError(
                    "another Claude SEO setup is already running. Wait for it to finish. If none is "
                    f"running, the lock expires {LOCK_STALE_SECONDS // 60} minutes after that setup started"
                )
            self.path.unlink(missing_ok=True)
            self._create()
        return self

    def __exit__(self, *_: object) -> None:
        # A setup that outlived the stale limit may have lost the lock to
        # another one, so remove it only while it is still ours.
        try:
            ours = self.path.read_text(encoding="utf-8") == self.token
        except OSError:
            return
        if ours:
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


def _interpreter_candidates() -> list[str]:
    """Paths of the running Python to build the environment from, in order.

    The venv module records the path it was started through. When that is a
    link into another folder, such as the ~/.local/bin/python3.13 that uv
    creates, the new Python looks for its standard library beside the link and
    cannot start. The resolved path always works, but it comes last: Homebrew's
    names a version folder that the next upgrade deletes.
    """
    base = getattr(sys, "_base_executable", None) or sys.executable
    return list(dict.fromkeys((sys.executable, base, os.path.realpath(base))))


def _create_venv(staged: Path, env: dict[str, str]) -> Path:
    """Create a venv without pip and return its Python, checked to start."""
    python = _venv_python(staged)
    failure: Exception | None = None
    for interpreter in _interpreter_candidates():
        shutil.rmtree(staged, ignore_errors=True)
        try:
            _run_checked(
                [interpreter, *ISOLATED, "-m", "venv", "--without-pip", str(staged)],
                env=env,
                stage="virtual environment creation",
            )
            _run_checked([str(python), *ISOLATED, "-c", "import encodings"], env=env, stage="virtual environment start check")
            return python
        except (OSError, RuntimeError) as exc:
            failure = failure or exc
    raise RuntimeError(f"{failure}\nSet CLAUDE_SEO_PYTHON to another supported Python and retry.")


def _install_runtime(root: Path, status: dict[str, Any], *, skip_browser: bool) -> bool:
    """Build the environment, swap it in and return whether Chromium is ready.

    The caller holds the setup lock. Rollback and cleanup happen here, so no
    other setup can start before they are done.
    """
    data_dir: Path = status["data_dir"]
    final_venv: Path = status["venv"]
    staged = data_dir / f".venv.next-{os.getpid()}"
    backup = data_dir / ".venv.previous"
    temp_state = data_dir / ".runtime-state.next"
    env = _safe_env(status)
    browser_ready = False
    previous_moved = False
    swapped = False
    committed = False
    try:
        print("Creating isolated Claude SEO environment...", flush=True)
        # venv bootstraps pip itself but discards ensurepip's output, so a
        # failing bootstrap would surface only as "ensurepip returned 1".
        # Running it as its own stage keeps pip's diagnostics visible.
        staged_python = _create_venv(staged, env)
        _run_checked(
            [str(staged_python), *ISOLATED, "-m", "ensurepip", "--upgrade", "--default-pip"],
            env=env,
            stage="pip bootstrap",
        )
        print("Installing Python packages. This can take a few minutes...", flush=True)
        # Without --no-cache-dir pip fills the user's own cache with about 165 MB
        # that no uninstall removes. The cache cannot serve an offline install:
        # pip asks the package index first.
        _run_checked(
            [str(staged_python), *ISOLATED, "-m", "pip", "install", "--disable-pip-version-check", "--no-cache-dir", "-r", str(root / "requirements.txt")],
            env=env,
            stage="dependency installation",
        )
        if not skip_browser:
            print("Downloading the headless browser (Chromium). This can take a few minutes...", flush=True)
            try:
                _run_checked(
                    [str(staged_python), *ISOLATED, "-m", "playwright", "install", "chromium"],
                    env=env,
                    stage="Chromium installation",
                )
                browser_ready = True
            except RuntimeError as exc:
                print(f"Browser setup incomplete: {_redact(str(exc))}", file=sys.stderr)
        _run_checked(
            [
                str(staged_python),
                *ISOLATED,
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
    except BaseException:  # Ctrl-C included: never leave a half-swapped runtime
        shutil.rmtree(staged, ignore_errors=True)
        temp_state.unlink(missing_ok=True)
        if not committed:
            if swapped:
                shutil.rmtree(final_venv, ignore_errors=True)
            if previous_moved and backup.exists():
                _replace_with_retry(backup, final_venv)
        raise
    return browser_ready


def command_setup(args: argparse.Namespace) -> int:
    if not _python_supported():
        print(_python_range_message(), file=sys.stderr)
        return 2
    root = _root()
    status = _status(root)
    _print_data_notice(status)
    try:
        # Everything that writes happens under the lock, so a second setup that
        # is refused changes nothing.
        with SetupLock(status["data_dir"] / ".setup.lock"):
            browser_ready = _install_runtime(root, status, skip_browser=args.skip_browser)
    except (OSError, RuntimeError) as exc:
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
        _print_data_notice(status)
        print("Claude SEO runtime is not ready. Run `/seo setup` and retry.", file=sys.stderr)
        return 3
    result = subprocess.run(
        [str(status["python_path"]), *ISOLATED, str(script), *args.script_args],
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
        "leftover_runtime": bool(status["leftover"]),
    }
    _print_data_notice(status)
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
    parser = argparse.ArgumentParser(
        prog="claude-seo",
        description="Claude SEO managed Python runtime",
        epilog=(
            "Exit codes: 0 success; 1 setup failed, previous environment kept; 2 usage error, "
            "unsupported Python or unknown script; 3 setup required; 10 setup finished without "
            "Chromium. run passes on the script's own exit code."
        ),
    )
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
