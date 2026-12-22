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
"""

import atexit
import importlib.util
import json
import os
import shlex
import shutil
import sys
import tempfile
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
(_BOX / "site" / "sitecustomize.py").write_text(
    "import os\n"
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
    "    pwd.getpwuid = getpwuid\n",
    encoding="utf-8",
)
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


@pytest.fixture(autouse=True)
def _short_command_line(request, monkeypatch):
    """The shared gate tests put pytest's own command into a plan. With many file names it is too
    long for a prompt, which then ends with one more sentence, and one of those tests fails."""
    if request.node.path.name == "test_approval_gate.py":
        monkeypatch.setattr(sys, "argv", sys.argv[:1])
