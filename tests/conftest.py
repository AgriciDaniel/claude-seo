"""Keeps the suite independent of the developer's own claude-seo profile and approvals.

CLAUDE_SEO_PROFILE_DIR is removed before pytest imports any test module: a
rejected value would otherwise stop the import of google_auth and abort
collection, and the installer tests in test_matomo_report.py expect the
default directory.

The approval gate keeps its key, plans and tickets in the account's own
~/.local/state/skill-approvals and lets no variable move that folder. Tests must
never touch it, so the folder is redirected here: in this process by replacing
the gate's home lookup, in Python children by a sitecustomize module that
answers the same lookup with a temporary folder. The launchers of hooks and scripts start Python
in isolated mode, which skips sitecustomize, so tests that go through it name
CLAUDE_SEO_TEST_HOOK_PYTHON as the interpreter: it does the same redirect first.
Windows has no account database and cannot start a shell script as an interpreter. There
the redirect answers the gate's own question for "~", and the interpreter is a virtual
environment, whose sitecustomize Python loads in isolated mode too.
"""

import atexit
import importlib.util
import json
import os
import shlex
import shutil
import sys
import sysconfig
import tempfile
import venv
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
GATE = ROOT / "scripts" / "approval_gate.py"

os.environ.pop("CLAUDE_SEO_PROFILE_DIR", None)
for _name in ("APPROVAL_TICKET", "CLAUDE_CODE_CHILD_SESSION", "CLAUDE_CODE_SESSION_ATTENDED"):
    os.environ.pop(_name, None)

_BOX = Path(tempfile.mkdtemp(prefix="claude-seo-gate-"))
atexit.register(shutil.rmtree, _BOX, ignore_errors=True)
GATE_HOME = _BOX / "home"
GATE_HOME.mkdir()
(_BOX / "site").mkdir()
_REDIRECT = (
    "import os, sys\n"
    "try:\n"
    "    import pwd\n"
    "except ImportError:\n"
    "    pwd = None\n"
    "home = os.environ.get('CLAUDE_SEO_TEST_GATE_HOME')\n"
    "if pwd and home:\n"
    "    real = pwd.getpwuid\n"
    "    def getpwuid(uid):\n"
    "        entry = list(real(uid))\n"
    "        entry[5] = home\n"
    "        return pwd.struct_passwd(entry)\n"
    "    pwd.getpwuid = getpwuid\n"
    "elif home:\n"
    "    expand = os.path.expanduser\n"
    "    def expanduser(path):\n"
    "        asked_by = os.path.basename(sys._getframe(1).f_code.co_filename)\n"
    "        return home if path == '~' and asked_by == 'approval_gate.py' else expand(path)\n"
    "    os.path.expanduser = expanduser\n"
)
(_BOX / "site" / "sitecustomize.py").write_text(_REDIRECT, encoding="utf-8")
os.environ["CLAUDE_SEO_TEST_GATE_HOME"] = str(GATE_HOME)
os.environ["CLAUDE_SEO_TEST_HOOK_PYTHON"] = sys.executable
if os.name == "posix":
    (_BOX / "run_hook.py").write_text(
        "import runpy, sys\n"
        f"sys.path.insert(0, {str(_BOX / 'site')!r})\n"
        "import sitecustomize\n"
        "del sys.path[0]\n"
        f"sys.executable = {str(_BOX / 'python-with-test-gate')!r}\n"  # what the script starts again keeps the redirect
        "while not sys.argv[1].endswith('.py'):\n"
        "    del sys.argv[1]\n"
        "del sys.argv[0]\n"
        "runpy.run_path(sys.argv[0], run_name='__main__')\n",
        encoding="utf-8",
    )
    _stand_in = _BOX / "python-with-test-gate"
    _stand_in.write_text(
        "#!/bin/sh\n"
        f"for a in \"$@\"; do [ \"$a\" = -c ] && exec {shlex.quote(sys.executable)} \"$@\"; done\n"
        f"exec {shlex.quote(sys.executable)} -I -X utf8 {shlex.quote(str(_BOX / 'run_hook.py'))} \"$@\"\n",
        encoding="utf-8",
    )
    _stand_in.chmod(0o755)
    os.environ["CLAUDE_SEO_TEST_HOOK_PYTHON"] = str(_stand_in)
else:
    venv.create(_BOX / "venv", with_pip=False)
    _paths = {"base": str(_BOX / "venv"), "platbase": str(_BOX / "venv")}
    _packages = Path(sysconfig.get_path("purelib", "venv", _paths))
    (_packages / "sitecustomize.py").write_text(_REDIRECT, encoding="utf-8")
    # The packages of the Python that runs the tests.
    (_packages / "parent.pth").write_text("\n".join(p for p in sys.path if p.endswith("site-packages")), encoding="utf-8")
    os.environ["CLAUDE_SEO_TEST_HOOK_PYTHON"] = str(
        Path(sysconfig.get_path("scripts", "venv", _paths)) / ("python.exe" if os.name == "nt" else "python"))
os.environ["PYTHONPATH"] = os.pathsep.join(
    p for p in (str(_BOX / "site"), os.environ.get("PYTHONPATH", "")) if p
)

# One gate module for the whole process, so every script under test shares it.
_spec = importlib.util.spec_from_file_location("approval_gate", GATE)
approval_gate = importlib.util.module_from_spec(_spec)
sys.modules["approval_gate"] = approval_gate
_spec.loader.exec_module(approval_gate)
approval_gate._home = lambda: GATE_HOME

# test_approval_gate.py is the shared test file, copied unchanged. It checks our
# copy of the gate, and the gate's own entries of our merged hooks.json: it wants
# no `args` in them, while our other hooks must keep the exec form.
os.environ.setdefault("APPROVAL_GATE", str(GATE))
if "APPROVAL_HOOKS" not in os.environ:
    _entries = json.loads((ROOT / "hooks" / "hooks.json").read_text("utf-8"))["hooks"]["PreToolUse"]
    _own = [
        {**entry, "hooks": [h for h in entry["hooks"] if "approval_gate.py" in h["command"]]}
        for entry in _entries
    ]
    (_BOX / "gate-hooks.json").write_text(
        json.dumps({"hooks": {"PreToolUse": [e for e in _own if e["hooks"]]}}), encoding="utf-8"
    )
    os.environ["APPROVAL_HOOKS"] = str(_BOX / "gate-hooks.json")

# These modules test what a script sends and how it reads the answer. That code
# runs only after approval, so there the gate lets a valid request through. The
# refusals are tested in test_gated_scripts.py, against the real gate.
AFTER_APPROVAL = {
    "test_banana_api_key_safety",
    "test_dataforseo_merchant_polling",
    "test_google_api_key_safety",
    "test_google_oauth_scopes",
    "test_indexing_notification_time",
    "test_indexing_notify",
    "test_indexing_notify_quota",
    "test_indexnow_cli_errors",
    "test_indexnow_key_scope",
    "test_nlp_analyze",
}


@pytest.fixture(autouse=True)
def _approved_requests(request, monkeypatch):
    if request.module.__name__.rpartition(".")[2] in AFTER_APPROVAL:

        def approve(plan_id=None, **values):
            approval_gate._core(**{"details": (), "params": None, "inputs": None, **values})

        monkeypatch.setattr(approval_gate, "gate_or_exit", approve)


# Tests of the shared file that write a path as a Unix shell takes it. With the backslashes of
# Windows the command names no file, so the hook has no opinion on it. The gate itself prints
# forward slashes: test_gated_scripts.py feeds the hook that printed command on every system.
UNIX_PATHS_ONLY = {
    "test_a_cut_line_says_so_and_approve_prints_it_whole",
    "test_a_fake_python3_or_gate_path_never_gets_the_ticket",
    "test_a_plan_of_an_older_version_counts_as_not_isolated_and_still_runs",
    "test_a_plan_with_an_impossible_lifetime_is_refused_even_with_a_right_seal",
    "test_a_plan_with_too_many_lines_for_a_prompt_goes_to_the_terminal",
    "test_a_wrapped_approve_is_refused_too",
    "test_cost_items_and_runs_come_first_and_outside_text_stays_in_its_quotes",
    "test_every_command_has_dash_i_if_and_only_if_the_plan_step_had_it",
    "test_hook_asks_and_adds_a_ticket_that_works",
    "test_hook_denies_where_nobody_is_asked",
    "test_hook_has_no_opinion_on_other_commands_and_other_copies",
    "test_hook_issues_no_ticket_in_an_unattended_run",
    "test_only_known_modes_get_a_prompt",
    "test_powershell_is_watched_and_sends_the_person_to_the_terminal",
    "test_prompt_text_is_one_clean_line",
    "test_the_prompt_shows_the_exact_command_that_runs",
    "test_the_whole_prompt_for_a_plain_plan",
}


def pytest_collection_modifyitems(items):
    if os.name == "nt":
        for item in items:
            if item.path.name == "test_approval_gate.py" and getattr(item, "originalname", "") in UNIX_PATHS_ONLY:
                item.add_marker(pytest.mark.skip(reason="the shared test writes Unix paths; see UNIX_PATHS_ONLY in conftest.py"))


@pytest.fixture(autouse=True)
def _short_command_line(request, monkeypatch):
    """The shared gate tests put pytest's own command into a plan. With many file names it is too
    long for a prompt, which then ends with one more sentence, and one of those tests fails."""
    if request.node.path.name == "test_approval_gate.py":
        monkeypatch.setattr(sys, "argv", sys.argv[:1])
