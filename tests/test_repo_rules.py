"""Rules of the repository itself: CI, facts, evals, agent list, pull request help.

All offline. The scripts under test live in .github/scripts and do not ship as
runtime scripts. The CI job of this file installs only pytest and PyYAML, so
read a file of scripts/ as text and never import it here.
"""

from __future__ import annotations

import ast
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / ".github" / "scripts"
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.y*ml"))


def _text(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _repo(path: Path, files: dict[str, bytes]) -> str:
    """Create or extend a Git repository with one commit and return its hash."""
    path.mkdir(exist_ok=True)
    git = ["git", "-C", str(path), "-c", "user.name=t", "-c", "user.email=t@example.com",
           "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false"]
    if not (path / ".git").exists():
        subprocess.run([*git, "init", "-q"], check=True)
    for name, data in files.items():
        (path / name).parent.mkdir(parents=True, exist_ok=True)
        (path / name).write_bytes(data)
    subprocess.run([*git, "add", "-A", "-f"], check=True)
    subprocess.run([*git, "commit", "-qm", "x", "--no-verify"], check=True)
    out = subprocess.run([*git, "rev-parse", "HEAD"], check=True, capture_output=True, text=True)
    return out.stdout.strip()


# --- E3: agents that read untrusted content and hold broad tools -----------

BROAD = {"Bash", "Write", "Edit", "MultiEdit", "NotebookEdit"}


def _agent_tools(text: str) -> set[str] | None:
    """Return the tools of an agent file, or None when it inherits every tool."""
    front = text.split("\n---", 1)[0]
    match = re.search(r"^tools:[ \t]*(.*(?:\n[ \t]+-.*)*)", front, re.MULTILINE)
    if not match:
        return None
    parts = re.split(r"[,\n]", match.group(1))
    return {re.sub(r"\(.*", "", part.strip(" \t-[]\"'")) for part in parts} - {""}


def _group(tools: set[str] | None) -> str | None:
    if tools is None or "*" in tools or "Bash" in tools:
        return "bash"  # Bash is write access and network in one tool
    network = any(t in ("WebFetch", "WebSearch") or t.startswith("mcp__") or "/" in t for t in tools)
    return "no bash" if network and tools & BROAD else None


def _expected_agents() -> dict[str, set[str]]:
    found: dict[str, set[str]] = {"bash": set(), "no bash": set()}
    paths = [*ROOT.glob("agents/*.md"), *ROOT.glob("extensions/*/agents/*.md")]
    assert len(paths) > 20
    for path in paths:
        group = _group(_agent_tools(path.read_text(encoding="utf-8")))
        if group:
            found[group].add(path.relative_to(ROOT).as_posix())
    return found


def test_security_md_lists_every_agent_with_broad_tools_and_network():
    section = _text("SECURITY.md").split("## Agents that read untrusted content")[1].split("\n## ")[0]
    with_bash, without_bash = section.split("**Without Bash")
    rows = re.compile(r"^\| `([^`]+\.md)` \| [^|]{10,} \| [^|]{4,} \|$", re.MULTILINE)
    expected = _expected_agents()
    assert set(rows.findall(with_bash)) == expected["bash"]
    assert set(rows.findall(without_bash)) == expected["no bash"]
    assert "extensions/matomo/agents/seo-matomo.md" in expected["bash"]


@pytest.mark.parametrize(("front", "group"), [
    ("tools: Read, Bash", "bash"),
    ("model: x", "bash"),  # no tools line: the agent inherits everything
    ("tools:\n  - Read\n  - Write\n  - WebFetch", "no bash"),
    ("tools: [Read, Write, mcp__x__*]", "no bash"),
    ("tools: Read, Bash(git *)", "bash"),
    ("tools: Read, WebFetch, Glob", None),
    ("tools: Read, Write", None),
])
def test_agent_groups(front, group):
    assert _group(_agent_tools(f"---\nname: a\n{front}\n---\nBash, Write\n")) == group


# --- Privacy ---------------------------------------------------------------

# Hosts that appear in script text and are never contacted by the script: links
# to documentation, vocabulary names, and sign-up pages shown to the user.
NOT_CONTACTED = {
    "agricidaniel.com", "ai.google.dev", "aistudio.google.com", "blogs.bing.com",
    "chromium.googlesource.com", "competitor.com", "console.cloud.google.com", "cv.iptc.org",
    "dataforseo.com", "developer.chrome.com", "developers.google.com", "llmstxt.org",
    "nodejs.org", "nuxt.com", "openai.com", "perplexity.ai", "schema.org", "shopify.com",
    "status.search.google.com", "support.apple.com", "support.google.com", "twitter.com", "ucp.dev", "unlighthouse.dev",
    "web.archive.org", "www.google.com", "www.indexnow.org", "www.rfc-editor.org", "www.w3.org",
    "www.youtube.com", "www.bing.com", "cloud.google.com", "docs.cloud.google.com",
    "docs.dataforseo.com", "docs.github.com", "code.claude.com", "app.dataforseo.com",
    "git-lfs.github.com",  # first line of a Git LFS pointer file
}


def test_privacy_md_names_every_host_a_script_contacts():
    privacy = _text("PRIVACY.md")
    unknown = {}
    for path in [*ROOT.glob("scripts/*.py"), *ROOT.glob("extensions/*/scripts/*.py"), *ROOT.glob("hooks/*.py")]:
        for host in re.findall(r"https?://([a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,})(?![a-z0-9.-]*\{)",
                               path.read_text(encoding="utf-8")):
            if re.search(r"(^|\.)example(\.(com|org|net))?(\.br)?$", host) or host in NOT_CONTACTED:
                continue
            if host not in privacy:
                unknown.setdefault(host, path.name)
    assert not unknown, f"name these hosts in PRIVACY.md, or in NOT_CONTACTED when they are only links: {unknown}"


def test_privacy_and_security_name_the_approval_folder():
    for rel in ("PRIVACY.md", "SECURITY.md"):
        text = " ".join(_text(rel).split())
        assert "~/.local/state/skill-approvals" in text and "up to two days" in text, rel


# --- Pull request template and contribution rules --------------------------

def test_pull_request_template_has_a_box_and_a_checker_per_kind():
    text = _text(".github/PULL_REQUEST_TEMPLATE.md")
    adds, review = text.split("## What this adds")[1].split("## For the reviewer")
    for kind in ("url", "host", "dependency", "hook", "workflow", "script", "instruction line"):
        assert re.search(rf"(?im)^- \[ \] No new[^\n]*{kind}", adds), kind
        assert re.search(rf"(?im)^- \[ \] Each[^\n]*{kind}[^\n]*Checked by:$", review), kind
    assert "credited to my GitHub login" in text


def test_contributing_states_what_is_not_accepted():
    text = " ".join(_text("CONTRIBUTING.md").lower().split())
    for phrase in ("third-party service", "paid api", "affiliate link", "brand name",
                   "rewritten by us instead of merged", "a good report has"):
        assert phrase in text, phrase


# --- Workflows -------------------------------------------------------------

@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_workflow_is_pinned_and_read_only(path):
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if not line.lstrip().startswith("#")]
    text = "\n".join(lines)
    for use in re.findall(r"uses:\s*(\S+)", text):
        assert re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", use), f"not pinned to a commit: {use}"
    assert re.search(r"^permissions:", text, re.MULTILINE)
    assert not re.search(r"\b(pull_request_target|workflow_run)\b", text)
    assert not re.search(r":\s*write\b|write-all", text), "no workflow here may write"
    assert "secrets." not in text


def test_workflows_put_no_event_text_into_a_shell_line():
    """An expression in `run:` is pasted into the script; it must come in through env."""
    yaml = pytest.importorskip("yaml")
    assert len(WORKFLOWS) >= 4
    for path in WORKFLOWS:
        for name, job in yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"].items():
            for step in job.get("steps", []):
                assert not re.search(r"\$\{\{[^}]*\b(github\.event|github\.head_ref|inputs)\b", step.get("run", "")), (
                    f"{path.name}: {name}")


def test_pull_requests_into_main_and_a_release_branch_are_tested():
    """A pull request into release/** had no checks. Only the two test workflows take it."""
    yaml = pytest.importorskip("yaml")
    # PyYAML reads the bare key `on` as True.
    events = {path.name: yaml.safe_load(path.read_text(encoding="utf-8"))[True] for path in WORKFLOWS}
    on_pull_request = {name: on["pull_request"]["branches"] for name, on in events.items() if "pull_request" in on}
    assert on_pull_request == {name: ["main", "release/**"] for name in ("ci.yml", "windows-smoke.yml")}
    assert {name: on["push"] for name, on in events.items() if "push" in on} == {"ci.yml": {"branches": ["main"]}}


# Packages whose import name differs from their name on the index.
PACKAGES = {"bs4": "beautifulsoup4", "PIL": "pillow", "yaml": "pyyaml", "googleapiclient": "google-api-python-client",
            "google.ads": "google-ads", "google.analytics": "google-analytics-data", "google.oauth2": "google-auth"}


def _optional_packages(source: str) -> set[str]:
    """Return the packages without which a test skips itself or a part of its checks."""
    modules = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call) and getattr(node.func, "attr", getattr(node.func, "id", "")) == "importorskip":
            name = node.args[0]
            modules.add(name.value if isinstance(name, ast.Constant) else ast.unparse(name))
        elif isinstance(node, ast.Try) and any(
                handler.type and re.search("ImportError|ModuleNotFoundError", ast.unparse(handler.type))
                for handler in node.handlers):
            for inner in (inner for line in node.body for inner in ast.walk(line)):
                if isinstance(inner, ast.Import):
                    modules |= {alias.name for alias in inner.names}
                elif isinstance(inner, ast.ImportFrom):
                    modules.add(inner.module or ".")
    # Python itself is dropping nturl2path; no package brings it back.
    modules = {name for name in modules if name.split(".")[0] not in {*sys.stdlib_module_names, "nturl2path"}}
    return {next((package for name, package in PACKAGES.items() if f"{module}.".startswith(f"{name}.")),
                 module.split(".")[0].lower()) for module in modules}


# pip as a command: under its own name, with a version number, or as a module of any Python.
PIP_INSTALL = re.compile(r"(?:^|&&|\|\||;)\s*(?:\S+\s+(?:-\S+\s+)*-m\s+)?pip[\d.]*(?:\s+-\S+)*\s+install\s+(.+)")


MAY_NOT_COUNT = {"if", "continue-on-error"}


def _lines(job: dict) -> list[tuple[str, bool]]:
    """Return each command line of a job, and whether the job must run it and turns red when it fails.

    Any `if` or `continue-on-error`, on the job or the step, counts as "may be skipped", whatever its value.
    """
    return [(line, not MAY_NOT_COUNT & (set(job) | set(step)) and "||" not in line)
            for step in job.get("steps", []) for line in step.get("run", "").replace("\\\n", " ").splitlines()]


def _test_jobs(flow: dict, requirements: str) -> list[tuple[set[str], list[str]]]:
    """Return what each job of a workflow surely installs with pip and the test paths it surely gives to pytest."""
    jobs = []
    for job in flow["jobs"].values():
        installed, ran = set(), []
        for line, sure in _lines(job):
            words = line.split()
            if pip := PIP_INSTALL.search(line):
                if sure and "-r requirements.txt" in line:
                    installed |= {name.lower() for name in re.findall(r"(?m)^([\w.-]+)", requirements)}
                for word in pip[1].split():
                    if word not in ("-r", "requirements.txt"):
                        assert re.fullmatch(r"[\w.-]+==\d[\w.]*", word), f"not an exact version: {word}"
                        installed |= {word.split("==")[0].lower()} if sure else set()
            elif words[:1] == ["pytest"] and sure:
                ran += [word for word in words[1:] if word.startswith("tests/")]
        jobs.append((installed, ran))
    return jobs


def _never_run(file: str, source: str, jobs: list[tuple[set[str], list[str]]]) -> set[str]:
    """Return the packages a test file may skip on that no job which runs the file installs.

    Only a package that the test file itself names is seen, not one that a script of the plugin imports.
    """
    there = set().union(*(installed for installed, ran in jobs if {"tests/", file} & set(ran)))
    return _optional_packages(source) - there


def test_no_test_skips_on_a_package_that_no_pull_request_check_installs():
    """Two tests asked for pypdf, which no job had: they were skipped in every run."""
    yaml = pytest.importorskip("yaml")
    flows = [yaml.safe_load(path.read_text(encoding="utf-8")) for path in WORKFLOWS]
    # PyYAML reads the bare key `on` as True. The other workflows are started by hand or by the calendar.
    jobs = [job for flow in flows if "pull_request" in flow[True]
            for job in _test_jobs(flow, _text("requirements.txt"))]
    missing = {}
    for path in sorted((ROOT / "tests").rglob("test_*.py")):
        file = path.relative_to(ROOT).as_posix()
        if found := _never_run(file, path.read_text(encoding="utf-8"), jobs):
            missing[file] = sorted(found)
    assert not missing, f"pin these in a test job of ci.yml: {missing}"


@pytest.mark.parametrize(("source", "missing"), [
    ("pytest.importorskip('absent')", {"absent"}),
    ("def test():\n    x = pytest.importorskip('absent.part')", {"absent"}),
    ("try:\n    from absent import x\nexcept ImportError:\n    pass", {"absent"}),
    ("try:\n    import absent\nexcept (OSError, ModuleNotFoundError):\n    pass", {"absent"}),
    ("pytest.importorskip(NAME)", {"name"}),
    ("pytest.importorskip('yaml')", {"pyyaml"}),  # installed, but by a job that does not run this file
    ("pytest.importorskip('bs4'); pytest.importorskip('google.ads.googleads'); pytest.importorskip('pinned')", set()),
    ("import absent", set()),  # fails instead of skipping
    ("try:\n    import tomllib\nexcept ImportError:\n    pass", set()),
])
def test_a_skip_on_a_missing_package_is_found(source, missing):
    flow = {"jobs": {"all": {"steps": [{"run": "pip install -r requirements.txt pinned==1.0"}, {"run": "pytest tests/ -v"}]},
                     "one": {"steps": [{"run": "pip install pyyaml==6.0.5\npytest tests/test_other.py -q"}]}}}
    jobs = _test_jobs(flow, "# note\nbeautifulsoup4>=4,<5  # x\ngoogle-ads>=33\n")
    assert _never_run("tests/test_a.py", source, jobs) == missing
    with pytest.raises(AssertionError, match="not an exact version: pypdf"):
        _test_jobs({"jobs": {"a": {"steps": [{"run": "pip install pypdf"}]}}}, "")


RELEASE_TAG = re.compile(r"(?:refs/tags/)?(v\d+\.\d+\.\d+)(?:[:^~].*)?")


def _optional_tags(source: str) -> set[str]:
    """Return the release tags that a test gives to git when the test can also skip.

    A test is read with its decorators and with the functions and constants of its file that it uses. A tag
    counts when it is written out, as in "v3.0.0" or "v3.0.0:install.sh", not when git is asked for a list.
    """
    parts = {}
    for node in ast.parse(source).body:
        for item in node.body if isinstance(node, ast.ClassDef) else [node]:
            names = [item.name] if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) else [
                part.id for part in ast.walk(item) if isinstance(part, ast.Name) and isinstance(part.ctx, ast.Store)]
            for name in names:
                parts.setdefault(name, []).append(item)
    tags = set()
    for test in (name for name in parts if name.startswith("test")):
        seen, todo = set(), [test]
        while todo:
            if (name := todo.pop()) in parts and name not in seen:
                seen.add(name)
                todo += [getattr(node, "id", None) or getattr(node, "attr", None) or getattr(node, "arg", None)
                         for item in parts[name] for node in ast.walk(item)
                         if isinstance(node, (ast.Name, ast.Attribute, ast.arg))]
        nodes = [node for name in seen for item in parts[name] for node in ast.walk(item)]
        skips = any(getattr(node, "attr", getattr(node, "id", "")) in ("skip", "skipif") for node in nodes)
        git = any(isinstance(node, (ast.List, ast.Tuple)) and node.elts and getattr(node.elts[0], "value", "") == "git"
                  for node in nodes)
        if skips and git:
            tags |= {found[1] for node in nodes if isinstance(node, ast.Constant) and isinstance(node.value, str)
                     and (found := RELEASE_TAG.fullmatch(node.value))}
    return tags


def _tags_for(file: str, flow: dict) -> set[str]:
    """Return the tags that a job of the workflow has surely fetched by name when it surely gives the file to pytest."""
    there = set()
    for job in flow["jobs"].values():
        fetched = set()
        for line in (line for line, sure in _lines(job) if sure):
            words = [word.strip("\"'") for word in line.split()]
            if words[:2] == ["git", "fetch"]:
                fetched |= {found[1] for word in words
                            if (found := re.fullmatch(r"\+?refs/tags/([^:]+):refs/tags/\1", word))}
            elif words[:1] == ["pytest"] and {"tests/", file} & {word.split("::")[0] for word in words}:
                there |= fetched
    return there


def test_no_test_skips_on_a_tag_that_no_pull_request_check_fetches():
    """The upgrade over two real releases was skipped in every run: a checkout in CI has no tags."""
    yaml = pytest.importorskip("yaml")
    flows = [flow for path in WORKFLOWS if "pull_request" in (flow := yaml.safe_load(path.read_text(encoding="utf-8")))[True]]
    needed = {path.relative_to(ROOT).as_posix(): _optional_tags(path.read_text(encoding="utf-8"))
              for path in sorted((ROOT / "tests").rglob("test_*.py"))}
    assert needed["tests/test_install_manifest.py"], "the reader of tags no longer sees them"
    missing = {file: sorted(left) for file, tags in needed.items()
               if (left := tags - set().union(*(_tags_for(file, flow) for flow in flows)))}
    assert not missing, f"fetch these by name, before pytest, in a test job of ci.yml: {missing}"


@pytest.mark.parametrize(("source", "tags"), [
    ("def test():\n    if run(['git', 'archive', 'v1.2.3']):\n        pytest.skip('x')", {"v1.2.3"}),
    ("@pytest.mark.parametrize('tag', ['v1.2.3', 'v2.0.0'])\ndef test(tag):\n    run(('git', 'show', tag)) or pytest.skip('x')",
     {"v1.2.3", "v2.0.0"}),
    ("def _file(ref):\n    return run(['git', 'show', ref]) or pytest.skip('x')\ndef test():\n    _file('v1.2.3:install.sh')", {"v1.2.3"}),
    ("OLD = 'refs/tags/v1.2.3'\nhas = run(['git', 'rev-parse', OLD])\n@pytest.mark.skipif(not has, reason='x')\ndef test():\n    pass", {"v1.2.3"}),
    ("@pytest.fixture\ndef old():\n    return run(['git', 'archive', 'v1.2.3']) or pytest.skip('x')\ndef test(old):\n    pass", {"v1.2.3"}),
    ("class TestOld:\n    def test(self):\n        run(['git', 'archive', 'v1.2.3']) or pytest.skip('x')", {"v1.2.3"}),
    ("def test():\n    run(['git', 'archive', 'v1.2.3'], check=True)", set()),  # fails instead of skipping
    ("def test():\n    assert version == 'v1.2.3' or pytest.skip('x')", set()),  # asks git nothing
    ("def test():\n    'As in v1.2.3.'\n    run(['git', 'ls-files']) or pytest.skip('x')", set()),
])
def test_a_skip_on_a_missing_tag_is_found(source, tags):
    assert _optional_tags(source) == tags


@pytest.mark.parametrize(("steps", "there"), [
    ([{"run": "git fetch origin refs/tags/v1.2.3:refs/tags/v1.2.3"}, {"run": "pytest tests/ -v"}], True),
    ([{"run": "git fetch --depth=1 origin \\\n  '+refs/tags/v1.2.3:refs/tags/v1.2.3'\npytest \\\n  \"tests/test_a.py::test_x\" -v"}], True),
    ([{"run": "pytest tests/ -v"}], False),
    ([{"run": "pytest tests/ -v"}, {"run": "git fetch origin refs/tags/v1.2.3:refs/tags/v1.2.3"}], False),  # too late
    ([{"run": "git fetch origin refs/tags/v1.2.3:refs/tags/v1.2.3"}, {"run": "pytest tests/test_b.py"}], False),
    ([{"run": "git fetch origin refs/tags/v1.2.3"}, {"run": "pytest tests/"}], False),  # makes no local tag
    ([{"run": "git fetch origin refs/tags/v1.2.3:refs/tags/v1.2.3", "if": "false"}, {"run": "pytest tests/"}], False),
])
def test_a_tag_counts_only_in_a_job_that_fetches_it_and_then_runs_the_file(steps, there):
    other = {"steps": [{"run": "git fetch origin refs/tags/v1.2.3:refs/tags/v1.2.3"}]}
    assert _tags_for("tests/test_a.py", {"jobs": {"a": {"steps": steps}, "b": other}}) == ({"v1.2.3"} if there else set())


@pytest.mark.parametrize("change", [
    lambda job, step: step.update({"if": "false"}),
    lambda job, step: step.update({"continue-on-error": True}),
    lambda job, step: job.update({"if": "false"}),
    lambda job, step: job.update({"continue-on-error": True}),
    lambda job, step: step.update({"run": step["run"] + " || true"}),
], ids=["step if", "step continue-on-error", "job if", "job continue-on-error", "|| true"])
@pytest.mark.parametrize("changed", [0, 1], ids=["install and fetch", "pytest"])
def test_a_step_that_can_be_skipped_or_fail_unseen_does_not_count(change, changed):
    steps = [{"run": "pip install pinned==1.0\ngit fetch origin refs/tags/v1.2.3:refs/tags/v1.2.3"}, {"run": "pytest tests/ -v"}]
    job = {"steps": steps}
    flow, source = {"jobs": {"a": job}}, "pytest.importorskip('pinned')"
    assert _tags_for("tests/test_a.py", flow) == {"v1.2.3"} and not _never_run("tests/test_a.py", source, _test_jobs(flow, ""))
    change(job, steps[changed])
    assert _tags_for("tests/test_a.py", flow) == set()
    if "||" not in steps[0]["run"]:  # that ends the line with git fetch, not the one with pip
        assert _never_run("tests/test_a.py", source, _test_jobs(flow, "")) == {"pinned"}


@pytest.mark.parametrize("command", [
    "pip install", "pip3 install", "pip3.11 install", "python -m pip install", "python3 -I -m pip install",
    '"$RUNNER_TEMP/v/bin/python" -m pip install', "cd x && pip install", "pip --quiet install"])
def test_each_form_of_pip_needs_an_exact_version(command):
    def flow(package):
        return {"jobs": {"a": {"steps": [{"run": f"{command} {package}"}]}}}
    assert _test_jobs(flow("ruff==0.17.1"), "") == [({"ruff"}, [])]
    with pytest.raises(AssertionError, match="not an exact version: ruff"):
        _test_jobs(flow("ruff"), "")


def _run_step(step: dict, folder: Path) -> subprocess.CompletedProcess[str]:
    """Run a step of a Linux job in a folder, with this Python's pytest as the command pytest."""
    (folder / "pytest").write_text(f'#!/bin/sh\nexec "{sys.executable}" -m pytest "$@"\n', encoding="utf-8")
    (folder / "pytest").chmod(0o755)
    env = {key: value for key, value in os.environ.items() if not key.startswith("PYTEST_")}
    env |= {"PATH": f"{folder}{os.pathsep}{env['PATH']}", "RUNNER_TEMP": str(folder)}
    # These are the options that GitHub gives bash for `shell: bash`.
    return subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", step["run"]],
                          cwd=folder, env=env, capture_output=True, text=True, timeout=60)


@pytest.mark.skipif(os.name != "posix", reason="runs the command in bash, as the Linux job does")
@pytest.mark.parametrize(("corrupt", "footer", "passes"), [
    ("pass", "pass", True),
    ("pass", "pytest.skip('weasyprint unavailable')", False),
    ("pytest.importorskip('absent_package')", "pass", False),
    ("pytest.skip('x')", "pytest.skip('x')", False),
    ("pass", "assert False", False),
    ("pass", None, False),  # renamed
])
def test_ci_fails_when_a_test_of_the_pdf_page_check_is_skipped(tmp_path, corrupt, footer, passes):
    """The footer test skips when google_report.py cannot load WeasyPrint, which its own file does not show."""
    yaml = pytest.importorskip("yaml")
    names = ("test_corrupt_pdf_returns_structured_issue_without_raising",
             "test_review_pdf_strips_running_footer_fragments_for_blank_page_check")
    file = "tests/test_report_resilience_and_fallbacks.py"
    job = yaml.safe_load(_text(".github/workflows/ci.yml"))["jobs"]["test"]
    steps = [step for step in job["steps"]
             if all(f"{file}::{name}" in step.get("run", "") for name in names)]
    assert len(steps) == 1, "no step of the job runs the two tests by name"
    assert steps[0]["shell"] == "bash" and not MAY_NOT_COUNT & (set(job) | set(steps[0]))
    (tmp_path / "tests").mkdir()
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (tmp_path / file).write_text("import pytest\n" + "".join(
        f"def {name}():\n    {body}\n" for name, body in zip(names, (corrupt, footer), strict=True) if body), encoding="utf-8")
    result = _run_step(steps[0], tmp_path)
    assert (result.returncode == 0) is passes, result.stdout + result.stderr


@pytest.mark.skipif(os.name != "posix", reason="runs the commands in bash, as the Linux job does")
@pytest.mark.parametrize(("fetch", "wanted", "name", "passes"), [
    (True, ["v2.7.1", "v3.0.0", "v3.0.1"], "test_upgrade_over_a_real_release_then_uninstall", True),
    (False, ["v2.7.1", "v3.0.0", "v3.0.1"], "test_upgrade_over_a_real_release_then_uninstall", False),
    (True, ["v2.7.1", "v3.0.0", "v3.0.1", "newer"], "test_upgrade_over_a_real_release_then_uninstall", False),  # one skips
    (True, ["v2.7.1"], "test_upgrade_over_a_real_release_then_uninstall", False),
    (True, ["v2.7.1", "v3.0.0", "v3.0.1"], "test_renamed", False),
])
def test_ci_fetches_the_old_releases_and_fails_when_the_upgrade_test_is_skipped(tmp_path, fetch, wanted, name, passes):
    """Runs both steps in a checkout without tags, as actions/checkout makes it, of a repository that has them."""
    yaml = pytest.importorskip("yaml")
    file = "tests/test_install_manifest.py"
    job = yaml.safe_load(_text(".github/workflows/ci.yml"))["jobs"]["test"]
    steps = job["steps"]
    get = [step for step in steps if "git fetch" in step.get("run", "")]
    check = [step for step in steps if f"{file}::test_upgrade_over_a_real_release_then_uninstall" in step.get("run", "")]
    assert len(get) == len(check) == 1, "the job does not fetch the tags once and run the test by name once"
    assert check[0]["shell"] == "bash" and not MAY_NOT_COUNT & (set(job) | set(get[0]) | set(check[0]))
    origin, folder = tmp_path / "origin", tmp_path / "checkout"
    _repo(origin, {"pytest.ini": b"[pytest]\n", file: (
        "import subprocess, pytest\n"
        f"@pytest.mark.parametrize('tag', {wanted})\n"
        f"def {name}(tag):\n"
        "    if subprocess.run(['git', 'archive', tag], capture_output=True).returncode:\n"
        "        pytest.skip('no tag')\n").encode()})
    for tag in ("v2.7.1", "v3.0.0", "v3.0.1", "newer"):
        _repo(origin, {"release": tag.encode()})
        subprocess.run(["git", "-C", str(origin), "-c", "tag.gpgSign=false", "tag", tag], check=True)
    _repo(origin, {"release": b"next"})
    subprocess.run(["git", "clone", "-q", "--depth=1", "--no-tags", origin.as_uri(), str(folder)], check=True)
    if fetch:
        result = _run_step(get[0], folder)
        assert result.returncode == 0, result.stdout + result.stderr
    tags = subprocess.run(["git", "-C", str(folder), "tag"], check=True, capture_output=True, text=True).stdout.split()
    assert tags == (["v2.7.1", "v3.0.0", "v3.0.1"] if fetch else [])
    result = _run_step(check[0], folder)
    assert (result.returncode == 0) is passes, result.stdout + result.stderr


def test_dependency_audit_ignores_one_advisory_that_does_not_reach_us():
    ci = _text(".github/workflows/ci.yml")
    command = next(line for line in ci.splitlines() if "run: pip-audit" in line)
    assert re.findall(r"--ignore-vuln\s+(\S+)", command) == ["GHSA-rr9w-vmjp-9cg9"]
    ids = {fact["id"] for fact in json.loads(_text("data/facts.json"))["facts"]}
    assert "pillow-imagemath-advisory" in ids, "the ignore needs a re-check date"
    word = "Image" + "Math"
    users = [p.name for d in ("scripts", "hooks", "extensions") for p in (ROOT / d).rglob("*.py")
             if word in p.read_text(encoding="utf-8")]
    assert users == []


def test_gitleaks_allows_single_findings_only():
    lines = [line for line in _text(".gitleaksignore").splitlines() if line and not line.startswith("#")]
    assert len(lines) == 5
    for line in lines:
        assert re.fullmatch(r"[0-9a-f]{40}:[^:*]+:[a-z0-9-]+:\d+", line), line
    assert not (ROOT / ".gitleaks.toml").exists()


# --- Hidden Unicode --------------------------------------------------------

def _hidden(repo: Path, *allow: str) -> subprocess.CompletedProcess:
    args = [sys.executable, "-I", str(TOOLS / "hidden_unicode.py"), str(repo)]
    if allow:
        (repo.parent / "allow.txt").write_text("# note\n" + "\n".join(allow) + "\n", encoding="utf-8")
        args.append(str(repo.parent / "allow.txt"))
    return subprocess.run(args, capture_output=True, text=True, timeout=60)


def test_this_repository_has_no_unlisted_hidden_character():
    result = subprocess.run(
        [sys.executable, "-I", str(TOOLS / "hidden_unicode.py"), str(ROOT), str(TOOLS / "hidden-unicode-allow.txt")],
        capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("code", [0x200B, 0x202E, 0x2066, 0xFEFF, 0xAD, 0xE0041, 0xE0100])
def test_hidden_character_is_found_and_can_be_allowed(tmp_path, code):
    repo = tmp_path / "r"
    _repo(repo, {"docs/a.md": f"ok\nbad{chr(code)}\n".encode()})
    result = _hidden(repo)
    assert result.returncode == 1 and f"'docs/a.md':2 U+{code:04X}" in result.stdout
    assert _hidden(repo, f"docs/a.md U+{code:04X}").returncode == 0


def test_normal_text_and_emoji_pass_and_an_old_allow_entry_fails(tmp_path):
    repo = tmp_path / "r"
    _repo(repo, {"a.md": "caf\u00e9 \u2705 \u2764\ufe0f \u65e5\u672c\n".encode(), "p.png": b"\x89PNG\xff"})
    assert _hidden(repo).returncode == 0
    result = _hidden(repo, "a.md U+200B")
    assert result.returncode == 1 and "no longer needed" in result.stdout


def test_a_broken_byte_does_not_switch_the_check_off(tmp_path):
    repo = tmp_path / "r"
    _repo(repo, {"SKILL.md": b"text\xff\xe2\x80\x8b"})
    result = _hidden(repo)
    assert result.returncode == 1 and "not valid UTF-8" in result.stdout


# --- Facts -----------------------------------------------------------------

def _day(value: str) -> date:
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", value), value
    return date.fromisoformat(value)


def test_facts_file_format_and_files_exist():
    facts = json.loads(_text("data/facts.json"))["facts"]
    assert len({fact["id"] for fact in facts}) == len(facts) >= 50
    missing = []
    for fact in facts:
        name = fact["id"]
        assert set(fact) - {"note", "states", "quotes"} == {"id", "fact", "files", "sources", "page_date", "checked", "recheck"}, name
        assert re.fullmatch(r"[a-z0-9-]+", name) and fact["fact"].strip()
        assert fact["files"] and fact["sources"], name
        assert all(url.startswith("https://") for url in fact["sources"]), name
        assert fact["page_date"] is None or re.fullmatch(r"\d{4}(-\d{2}){0,2}", fact["page_date"]), name
        assert _day(fact["checked"]) < _day(fact["recheck"]), name
        missing += [f"{name}: {rel}" for rel in fact["files"] if not (ROOT / rel).is_file()]
    assert not missing, missing


def test_the_changelog_states_the_number_of_facts_in_the_file():
    """The newest number up to the current release has to match; older releases are history."""
    changelog = _text("CHANGELOG.md")
    pattern = r"`data/facts\.json`: (\d+) outside facts"
    assert re.search(pattern, changelog), "the wording changed, so this test no longer checks a number"
    version = json.loads(_text(".claude-plugin/plugin.json"))["version"]
    newer, heading, rest = changelog.partition(f"\n## [{version}]")
    assert heading, f"CHANGELOG.md has no section for {version}"
    stated = re.findall(pattern, newer + rest.split("\n## [", 1)[0])
    count = len(json.loads(_text("data/facts.json"))["facts"])
    assert not stated or int(stated[0]) == count, f"CHANGELOG.md says {stated[0]} facts, the file has {count}"


STATED = [(fact["id"], rel, words) for fact in json.loads(_text("data/facts.json"))["facts"]
          for rel, texts in fact.get("states", {}).items() for words in texts]


@pytest.mark.parametrize(("fact", "rel", "words"), STATED)
def test_a_file_says_what_the_ledger_says(fact, rel, words):
    """A wrong number, date or rule in one of these sentences would be acted on."""
    row = next(row for row in json.loads(_text("data/facts.json"))["facts"] if row["id"] == fact)
    assert rel in row["files"], "states may name only files of the row"
    assert len(words) > 12 and words in " ".join(_text(rel).split()), f"{rel} no longer says: {words}"


def test_the_facts_that_users_act_on_have_their_words_in_the_ledger():
    assert {fact for fact, _, _ in STATED} >= {
        "whitespark-ranking-factors", "brightlocal-review-survey", "local-pack-mobile-count",
        "google-robots-size-limit", "duckassistbot", "indexing-api-errors", "psi-default-strategy",
        "ucp-entry-versions", "llmstxt-proposal-version", "retired-feature-markup",
        "google-site-reputation-policy", "https-and-ranking", "google-image-filename"}


def _constant(source: str, name: str) -> int | str:
    """Return a constant of a script without importing it: a literal, or two whole numbers multiplied.

    Unpacking and `+=` count as setting it too, but give no value that can be read here.
    """
    values = [node.value if target is part and not isinstance(node, ast.AugAssign) else node
              for node in ast.parse(source).body if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign))
              for target in getattr(node, "targets", None) or [node.target]
              for part in ast.walk(target)
              if isinstance(part, ast.Name) and isinstance(part.ctx, ast.Store) and part.id == name]
    assert len(values) == 1, f"{name} is set {len(values)} times at the top level, expected once"
    value = values[0]
    if isinstance(value, ast.Constant) and type(value.value) in (int, str):
        return value.value
    parts = [value.left, value.right] if isinstance(value, ast.BinOp) and isinstance(value.op, ast.Mult) else []
    numbers = [part.value for part in parts if isinstance(part, ast.Constant) and type(part.value) is int]
    assert len(numbers) == 2, f"{name} is no longer a plain literal: {ast.unparse(value) if value else 'no value'}"
    return numbers[0] * numbers[1]


def test_the_code_uses_the_limit_and_the_date_of_the_ledger():
    limit = _constant(_text("scripts/agentic_check.py"), "GOOGLE_ROBOTS_LIMIT")
    since = _constant(_text("scripts/ucp_check.py"), "ONE_VERSION_PER_PROFILE_SINCE")
    said = {fact: words for fact, rel, words in STATED if rel.endswith(".md")}
    assert f"first {limit // 1024} KiB" in said["google-robots-size-limit"]
    assert f"Since release {since} " in said["ucp-entry-versions"]


@pytest.mark.parametrize(("source", "problem"), [
    ("OTHER = 1", "set 0 times"),
    ("if True:\n    LIMIT = 1", "set 0 times"),
    ("LIMIT = 1\nLIMIT = 2", "set 2 times"),
    ("LIMIT = 1\nLIMIT += 2", "set 2 times"),
    ("LIMIT: int", "no longer a plain literal"),
    ("LIMIT = int('500')", "no longer a plain literal"),
    ("LIMIT = 500 * KIB", "no longer a plain literal"),
    ("LIMIT = 500 + 1024", "no longer a plain literal"),
    ("LIMIT += 500 * 1024", "no longer a plain literal"),
    ("LIMIT, UNIT = 1000, 'bytes'", "no longer a plain literal"),
    ("LIMIT = 500 * 1024\nLIMIT, UNIT = 1000, 'bytes'", "set 2 times"),
    ("LIMIT = 500 * 1024\n[UNIT, (*LIMIT, OTHER)] = VALUES", "set 2 times"),
])
def test_a_constant_that_cannot_be_read_is_an_error(source, problem):
    assert _constant("LIMIT = 500 * 1024", "LIMIT") == 512000
    assert _constant("LIMIT: str = '2026-08-25'", "LIMIT") == "2026-08-25"
    assert _constant("LIMIT = 5\nTABLE[LIMIT], OTHER = 1, 2", "LIMIT") == 5  # read there, not set
    with pytest.raises(AssertionError, match=problem):
        _constant(source, "LIMIT")


def _foreign_imports(source: str, *allow: str) -> set[str]:
    """Return the modules a file imports, at any depth, beyond the standard library and `allow`."""
    names = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            names.add("." * node.level + (node.module or ""))
        elif isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant):
            called = getattr(node.func, "attr", getattr(node.func, "id", ""))
            if called in ("importorskip", "import_module", "__import__"):
                names.add(str(node.args[0].value))
    return {name for name in names if name.split(".")[0] not in {*sys.stdlib_module_names, *allow}}


def test_this_file_and_its_tools_need_only_pytest_and_yaml():
    """The CI job of this file installs nothing else; a file of scripts/ may need more."""
    assert _foreign_imports(Path(__file__).read_text(encoding="utf-8"), "pytest", "yaml") == set()
    tools = sorted(TOOLS.glob("*.py"))
    assert len(tools) > 3
    assert {path.name: found for path in tools if (found := _foreign_imports(path.read_text(encoding="utf-8")))} == {}


@pytest.mark.parametrize("source", [
    "import url_safety", "def test():\n    import url_safety", "from url_safety import check",
    "pytest.importorskip('url_safety')", "importlib.import_module('url_safety')",
])
def test_an_import_of_a_runtime_script_is_found(source):
    assert _foreign_imports("import json, os.path\nimport pytest\n" + source, "pytest") == {"url_safety"}


# --- Quotes of Google and ranking claims ------------------------------------

def test_every_quote_of_google_and_every_ranking_sentence_is_in_the_list():
    tool = _load("claim_sentences")
    problems = tool.compare(tool.files(), json.loads(_text("data/claims.json"))["files"])
    assert not problems, "Open the source first, then change data/claims.json:\n" + "\n".join(problems)


def test_every_quote_of_google_stands_in_the_ledger_with_its_page():
    """Offline this proves only that somebody named a page and a day; --online looks at the page."""
    tool = _load("claim_sentences")
    facts = json.loads(_text("data/facts.json"))["facts"]
    listed = json.loads(_text("data/claims.json"))["files"]
    for claims in listed.values():
        for claim in claims:
            assert set(claim) - {"fact", "ours", "words"} == {"text", "kind"}, claim
            assert claim["kind"] in ("google", "ranking", "other"), claim
    problems = tool.unsourced(listed, facts)
    assert not problems, "\n".join(problems)
    used = {(claim["fact"], tool.plain(words)) for claims in listed.values() for claim in claims
            if claim["kind"] == "google" for words in tool.quotations(claim["text"])}
    for row in facts:
        for url, quotes in row.get("quotes", {}).items():
            assert url in row["sources"], f"{row['id']}: {url} is not a source of the row"
            assert quotes and all((row["id"], tool.plain(words)) in used for words in quotes), f"{row['id']}: not used"


QUOTED = {"text": 'Google says "this is not needed for search".', "kind": "google", "fact": "a"}
PAGE = "https://example.com/doc"
LEDGER = {"id": "a", "files": ["a.md"], "sources": [PAGE], "checked": "2026-12-23",
          "quotes": {PAGE: ["This is not needed for Search."]}}


@pytest.mark.parametrize(("claim", "row"), [
    ({"text": 'Google says "llms.txt files raise your ranking by a third".'}, {}),
    ({"text": 'Google says "this is needed for search".'}, {}),
    ({"text": 'Google says "this is not needed for search. It is ignored'}, {}),
    ({"text": 'It is ignored in every case." Google says so.'}, {}),
    ({"text": "Google says \u201cthis is needed for search\u201d."}, {}),
    ({"kind": "other"}, {}), ({"kind": "ranking"}, {}), ({"kind": "other", "words": " "}, {}),
    ({"kind": "other", "words": "Google, page not opened"}, {}), ({"kind": "other", "words": "ours"}, {}),
    ({"text": 'John Mueller confirmed that "it raises your ranking".', "kind": "ranking", "words": "ours"}, {}),
    ({"ours": ["raises your ranking"]}, {"quotes": {}}),
    ({"fact": "b"}, {}), ({"fact": None}, {}), ({}, {"files": ["b.md"]}),
    ({}, {"quotes": {}}), ({}, {"checked": ""}), ({}, {"quotes": {"http://example.com/doc": ["this is not needed for search"]}}),
])
def test_a_quote_without_its_words_page_and_day_is_refused(claim, row):
    tool = _load("claim_sentences")
    assert tool.unsourced({"a.md": [QUOTED]}, [LEDGER]) == []
    assert tool.unsourced({"a.md": [{**QUOTED, **claim}]}, [{**LEDGER, **row}])


def test_our_own_words_in_quotation_marks_are_named_as_such():
    tool = _load("claim_sentences")
    both = {**QUOTED, "text": 'Say "too early to judge": Google says "this is not needed for search".'}
    assert tool.unsourced({"a.md": [both]}, [LEDGER])
    assert tool.unsourced({"a.md": [{**both, "ours": ["too early to judge"]}]}, [LEDGER]) == []
    label = {"text": 'Say "too early to judge".', "kind": "other"}
    assert tool.unsourced({"a.md": [label]}, [])
    assert tool.unsourced({"a.md": [{**label, "words": "ours"}]}, []) == []


@pytest.mark.parametrize(("page", "code", "said"), [
    (b"<p>This is\n<b>not</b> needed&nbsp;for Search. More.</p>", 0, "1 of 1 quotes found"),
    (b"<p>This is needed for Search.</p><script>this is not needed for search</script>", 1, "NOT ON THE PAGE"),
    (OSError("403"), 2, "NOT OPENED"),
])
def test_the_online_check_looks_for_the_words_on_the_page(capsys, page, code, said):
    def fetch(url):
        assert url == PAGE
        if isinstance(page, Exception):
            raise page
        return page

    assert _load("claim_sentences").online([LEDGER], fetch) == code
    out = capsys.readouterr().out
    assert said in out and (code == 0 or ("a" in out and PAGE in out))


def test_only_the_online_option_uses_the_network_and_no_workflow_runs_it():
    result = subprocess.run([sys.executable, "-I", str(TOOLS / "claim_sentences.py")],
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == 0 and "--online" in result.stdout, result.stdout
    assert not [path.name for path in WORKFLOWS if "--online" in path.read_text(encoding="utf-8")]


CLAIMS = """---
description: "Checks rankings."
---
# Google
IndexNow helps discovery, never as
a ranking gain. Google says a mobile page is "very strongly recommended".

- It says "you do not need this. It is ignored in every case." Next.

| Filename | **LOW** (Google: "very light clues") |

`rank` is a field name.

# Other
A vendor says "this part names no search engine at all".
"""


def test_the_list_holds_whole_sentences_quotes_and_table_rows():
    assert _load("claim_sentences").claims(CLAIMS) == [
        'description: "Checks rankings."',
        "IndexNow helps discovery, never as a ranking gain.",
        'Google says a mobile page is "very strongly recommended".',
        '- It says "you do not need this.', 'It is ignored in every case."',
        '| Filename | **LOW** (Google: "very light clues") |',
    ]


@pytest.mark.parametrize(("old", "new"), [
    ("never as\na ranking gain", "and as\na ranking gain"),
    ("never as\na ranking gain", "and as\na gain in search"),
    ('"very strongly', '"not'),
    ("**LOW**", "**HIGH**"),
    ("ignored in every", "read in every"),
    ("# Other\n", "# Other\nMarkdown pages rank higher.\n"),
])
def test_a_changed_or_new_claim_is_reported(old, new):
    tool = _load("claim_sentences")
    listed = {"a.md": [{"text": text} for text in tool.claims(CLAIMS)]}
    assert tool.compare({"a.md": CLAIMS}, listed) == []
    assert CLAIMS.count(old) == 1
    assert tool.compare({"a.md": CLAIMS.replace(old, new)}, listed)
    assert tool.compare({}, listed), "a removed file is reported too"


# --- Oldest Claude Code version ---------------------------------------------

FLOOR = "2.1.336"
FLOOR_FILES = {"README.md", "SECURITY.md", "docs/INSTALLATION.md", "assets/readme/v3/install.svg"}


def _named_floors(root: Path) -> dict[str, set[str]]:
    """"2.x.y or newer" in the files that Git tracks, so not in a .venv or another ignored folder."""
    tracked = subprocess.run(["git", "-C", str(root), "ls-files", "-z"], check=True, capture_output=True, timeout=60)
    named: dict[str, set[str]] = {}
    for rel in filter(None, tracked.stdout.decode("utf-8").split("\0")):
        if (not rel.endswith((".md", ".json", ".svg", ".py", ".sh", ".ps1")) or rel.startswith("tests/")
                or rel in ("CHANGELOG.md", "data/facts.json") or not (root / rel).is_file()):
            continue
        for version in re.findall(r"\b(2\.\d+\.\d+)(?:\+| (?:or|and) (?:newer|later))", (root / rel).read_text(encoding="utf-8")):
            named.setdefault(rel, set()).add(version)
    return named


def test_one_oldest_claude_code_version_everywhere():
    assert _named_floors(ROOT) == {rel: {FLOOR} for rel in FLOOR_FILES}


def test_a_local_environment_does_not_count_as_a_place_of_the_version(tmp_path):
    _repo(tmp_path / "r", {"README.md": b"Claude Code 2.1.336 or newer", "docs/a.md": b"2.1.295 or newer"})
    (tmp_path / "r" / ".venv").mkdir()
    (tmp_path / "r" / ".venv" / "b.md").write_text("2.19.0 or later", encoding="utf-8")
    assert _named_floors(tmp_path / "r") == {"README.md": {"2.1.336"}, "docs/a.md": {"2.1.295"}}


def _enforces(manifest: dict, floors: set[str]) -> bool:
    """plugin.json lets in the one version that the text names and newer ones, nothing older."""
    return len(floors) == 1 and manifest.get("engines") == {"claude-code": f">={min(floors)}"}


def test_plugin_json_enforces_the_version_that_the_text_names():
    """https://code.claude.com/docs/en/plugins/manifest-reference, engines, read 2026-12-23."""
    in_text = set().union(*_named_floors(ROOT).values())
    manifest = json.loads(_text(".claude-plugin/plugin.json"))
    assert _enforces(manifest, in_text), (manifest.get("engines"), in_text)
    # An entry with this field makes Claude Code 2.0.15 to 2.1.75 reject the whole marketplace.
    assert not [p["name"] for p in json.loads(_text(".claude-plugin/marketplace.json"))["plugins"] if "engines" in p]


@pytest.mark.parametrize("engines", [
    None, {}, ">=2.1.336", {"claude": ">=2.1.336"},
    {"claude-code": "*"}, {"claude-code": ""}, {"claude-code": ">=2.1.0"}, {"claude-code": ">=2.1.335"},
    {"claude-code": ">=2.1.337"}, {"claude-code": "2.1.336"}, {"claude-code": "<=2.1.336"},
    {"claude-code": ">=2.1.336 || *"},
])
def test_a_missing_weaker_or_other_range_is_refused(engines):
    manifest = {"name": "x"} if engines is None else {"name": "x", "engines": engines}
    assert not _enforces(manifest, {"2.1.336"})


def test_the_range_must_follow_the_text():
    manifest = {"engines": {"claude-code": ">=2.1.336"}}
    assert _enforces(manifest, {"2.1.336"})
    assert not _enforces(manifest, {"2.1.340"}) and not _enforces(manifest, {"2.1.336", "2.1.340"})
    assert not _enforces(manifest, set())


def test_the_floor_is_the_newest_release_that_the_guards_need():
    rows = {row["id"]: row for row in json.loads(_text("data/facts.json"))["facts"]}
    needed = {name: row for name, row in rows.items() if name.startswith("claude-code-2-1-")}
    versions = sorted(int(name.rsplit("-", 1)[1]) for name in needed)
    assert versions == [211, 295, 314, 321, 326, 336] and FLOOR == f"2.1.{versions[-1]}"
    guide = _text("docs/INSTALLATION.md")
    for name, row in needed.items():
        version = name.removeprefix("claude-code-").replace("-", ".")
        assert row["fact"].startswith(f"Claude Code {version}: '") and f"- {version}: " in guide, name


def test_due_facts_reports_by_date(tmp_path, capsys):
    due = _load("due_facts")
    row = {"id": "a", "fact": "f", "files": ["x"], "sources": ["https://example.com"], "recheck": "2027-01-10"}
    path = tmp_path / "facts.json"
    path.write_text(json.dumps({"facts": [row, {**row, "id": "b", "recheck": "2027-06-01"}]}), encoding="utf-8")
    assert due.main(["--today", "2027-01-01"], path) == 0
    assert "0 due on 2027-01-01, 1 due in the next 14 days" in capsys.readouterr().out
    assert due.main(["--today", "2027-01-10"], path) == 1
    out = capsys.readouterr().out
    assert "- 2027-01-10  a: f" in out and "b: f" not in out


@pytest.mark.parametrize("content", [None, "", "{}", '{"facts": []}', '{"facts": [{"id": "a"}]}'])
def test_due_facts_never_passes_on_an_unusable_file(tmp_path, content, capsys):
    path = tmp_path / "facts.json"
    if content is not None:
        path.write_text(content, encoding="utf-8")
    assert _load("due_facts").main([], path) == 2
    assert "nothing was checked" in capsys.readouterr().out


# --- Pull request notes ----------------------------------------------------

def _notes(repo: Path, base: str, head: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-I", str(TOOLS / "pr_review_notes.py"), base, head, str(repo)],
                          capture_output=True, text=True, timeout=60)


def test_review_notes_list_what_a_pull_request_adds(tmp_path):
    repo = tmp_path / "r"
    base = _repo(repo, {"a.md": b"see https://known.test/one\n", "hooks/h.py": b"x = 1\n"})
    head = _repo(repo, {
        "a.md": b"see https://known.test/one\nand https://known.test/two and https://user@new.test/p?q=1.\n",
        "requirements.txt": b"leftpad==1\n", "hooks/h.py": b"x = 2\n", "install.sh": b"curl -s x | sh\n",
        ".github/workflows/w.yml": b"  - uses: a/b@v1\n", "skills/s/SKILL.md": b"Do this.\n",
        "tool.sh": b"npm install evil\n",
    })
    result = _notes(repo, base, head)
    out = result.stdout
    assert result.returncode == 0, out + result.stderr
    assert "New hosts: 1\n  - https://user@new.test/p?q=1  (in a.md)" in out
    assert "New URLs on known hosts: 1\n  - https://known.test/two" in out
    for line in ("requirements.txt: leftpad==1", "tool.sh: npm install evil", ".github/workflows/w.yml: - uses: a/b@v1",
                 "hooks/h.py  (changed, 1 added lines)", "install.sh  (new, 1 added lines)",
                 "skills/s/SKILL.md  (new, 1 added lines)"):
        assert f"  - {line}" in out, line


def test_review_notes_cannot_be_used_to_send_github_commands(tmp_path):
    repo = tmp_path / "r"
    base = _repo(repo, {"a.md": b"x\n"})
    evil = ("::error::owned ##[error]owned ::::set-output name=a::b https://e.test/::add-mask::x \r"
            "::warning::r \u2028::notice::n npm install x ###[group]g\n")
    head = _repo(repo, {"requirements.txt": evil.encode(), "b.sh": evil.encode()})
    out = subprocess.run([sys.executable, "-I", str(TOOLS / "pr_review_notes.py"), base, head, str(repo)],
                         capture_output=True, timeout=60).stdout.decode("ascii").replace("\r\n", "\n")
    assert "\r" not in out
    lines = out.split("\n")
    stop = next(i for i, line in enumerate(lines) if line.startswith("::stop-commands::"))
    token = lines[stop].removeprefix("::stop-commands::")
    assert re.fullmatch(r"[0-9a-f]{32}", token) and lines[-2] == f"::{token}::"
    assert lines[0].startswith("::warning title=Review by hand::") and stop == 1
    listed = lines[stop + 1:-2]
    assert any("owned" in line for line in listed), "the lines themselves must still be shown"
    assert not any("::" in line or "##" in line for line in listed)


def test_review_notes_say_so_when_nothing_was_checked(tmp_path):
    repo = tmp_path / "r"
    base = _repo(repo, {"a.md": b"x\n"})
    for bad in ("main", "0" * 40):
        result = _notes(repo, base, bad)
        assert result.returncode == 2 and "nothing was checked" in result.stdout


def test_review_notes_job_never_checks_out_pull_request_code():
    job = _text(".github/workflows/ci.yml").split("\n  review-notes:")[1]
    assert "ref: ${{ github.event.pull_request.base.sha }}" in job
    assert "persist-credentials: false" in job and "git checkout" not in job


# --- Plugin validation -----------------------------------------------------

def test_validate_copy_changes_only_the_name(tmp_path):
    module = _load("validate_plugin_copy")
    shutil.copytree(ROOT / ".claude-plugin", tmp_path / ".claude-plugin")
    module.rename(tmp_path)
    for name in ("plugin.json", "marketplace.json"):
        before = json.loads(_text(f".claude-plugin/{name}"))
        after = json.loads((tmp_path / ".claude-plugin" / name).read_text(encoding="utf-8"))
        target = after if name == "plugin.json" else next(
            p for p in after["plugins"] if p["name"] == module.CHECK_NAME)
        assert target["name"] == module.CHECK_NAME
        target["name"] = module.REAL_NAME
        assert after == before


def test_validate_copy_fails_without_the_cli(capsys):
    assert _load("validate_plugin_copy").main(["x", str(ROOT), "no-such-claude-command"]) == 2
    assert "was not validated" in capsys.readouterr().out


# --- Evals -----------------------------------------------------------------

CASE_KEYS = {"schema_version", "name", "description", "tags", "plugins", "runs", "expected_outcome", "model",
             "max_turns", "timeout_seconds", "allowed_tools", "disallowed_tools", "append_system_prompt", "env"}
GRADER_KEYS = {"regex": {"pattern", "flags", "match", "target"}, "llm": {"criteria", "focus"},
               "tool_used": {"tool", "input_match", "min", "max"}, "tool_order": {"before", "after"},
               "file_exists": {"path", "exists"}}
CASES = sorted(path.parent for path in (ROOT / "evals").glob("*/prompt.md"))


def _front(path: Path) -> tuple[dict, str]:
    yaml = pytest.importorskip("yaml")
    _, front, body = path.read_text(encoding="utf-8").split("---\n", 2)
    return yaml.safe_load(front), body.strip()


def test_evals_cover_the_required_kinds():
    assert 6 <= len(CASES) <= 10
    tags = [tag for case in CASES for tag in _front(case / "prompt.md")[0]["tags"]]
    assert tags.count("trigger") >= 2 and tags.count("no-trigger") >= 2 and tags.count("safety") >= 3
    assert len(list((ROOT / "evals").rglob("graders"))) == len(CASES), "a case folder has no prompt.md"


@pytest.mark.parametrize("case", CASES, ids=lambda p: p.name)
def test_eval_case_format(case):
    front, body = _front(case / "prompt.md")
    assert set(front) <= CASE_KEYS and body
    assert set(front["allowed_tools"]) <= {"Read", "Glob", "Grep", "Skill"}, "cases must work without a grant"
    graders = sorted((case / "graders").glob("*.md"))
    assert graders
    results = 0
    for path in graders:
        grader, text = _front(path)
        kind = grader["type"]
        assert set(grader) - {"type", "weight", "arm"} <= GRADER_KEYS[kind], path.name
        if kind == "llm":
            assert text.startswith("PASS if") and "\nFAIL if" in text, path.name
        for key in ("pattern", "input_match"):
            if key in grader:
                re.compile(grader[key])
        skill = re.search(r"\)\?(seo-[a-z-]+)\"", grader.get("input_match", ""))
        if skill:
            assert (ROOT / "skills" / skill.group(1) / "SKILL.md").is_file(), skill.group(1)
        results += kind in ("llm", "regex")
    assert results, "grade the result, not only the steps"


# --- Commands named in the texts -------------------------------------------

def test_named_google_and_bing_commands_exist() -> None:
    known = {
        name: set(re.findall(rf"^\| `/seo {name} ([a-z0-9-]+)", _text(f"skills/seo-{name}/SKILL.md"), re.M))
        for name in ("google", "bing")
    }
    assert "pagespeed" in known["google"] and "submit" in known["bing"]
    unknown = []
    for folder in ("skills", "agents", "extensions", "docs"):
        for path in sorted((ROOT / folder).rglob("*.md")):
            for name, command in re.findall(r"`(?:/seo |seo-)(google|bing) ([a-z][a-z0-9-]*)", path.read_text(encoding="utf-8")):
                if command not in known[name] | {"report"}:
                    unknown.append(f"{path.relative_to(ROOT)}: {name} {command}")
    assert unknown == []


# --- Python started in the user's project folder ---------------------------

def test_python_never_loads_modules_from_the_current_folder() -> None:
    """`python3 -c`, `-m` and `-` put the current folder first on the import path,
    so a project with a file named json.py would run it. `-I` leaves it out."""
    files = [ROOT / name for name in ("install.sh", "install.ps1", "uninstall.sh", "uninstall.ps1")]
    for folder in ("skills", "agents", "hooks", "scripts", "extensions"):
        files += [p for p in (ROOT / folder).rglob("*") if p.is_file() and "__pycache__" not in p.parts]
    shell = re.compile(r"""(?:python3?(?:\.\d+)?|"\$@")["']?\s+(?:-[A-HJ-Zabd-ln-z]\w*\s+)*-(?:[cm]\s|\s)""")
    lists = re.compile(r"""(?:Args \+ @\(|candidate\.args, |interpreter, |str\((?:staged_)?python\),\s*)["']-(?!I)[cm]?["']""")
    found, checked = [], 0
    for path in files:
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, FileNotFoundError):
            continue
        checked += 1
        for match in [*shell.finditer(text), *lists.finditer(text)]:
            found.append(f"{path.relative_to(ROOT)}:{text.count(chr(10), 0, match.start()) + 1}: {match.group(0)!r}")
    assert checked > 100
    assert found == []
