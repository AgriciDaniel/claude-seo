"""--output of the page scripts: data files in the working or temporary folder, no links, no silent overwrite."""

from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from gate_helpers import load

ROOT = Path(__file__).resolve().parents[1]
output_file = load("scripts/output_file.py")


@pytest.fixture
def work(tmp_path, monkeypatch):
    """A working folder, a temporary folder and a folder that is neither."""
    for name in ("work", "temp", "other"):
        (tmp_path / name).mkdir()
    monkeypatch.chdir(tmp_path / "work")
    monkeypatch.setattr(output_file, "_roots", lambda: [(tmp_path / n).resolve() for n in ("work", "temp")])
    return tmp_path


def refused(path, suffixes=output_file.PAGE, **kw) -> str:
    with pytest.raises(output_file.OutputRefused) as caught:
        output_file.check(str(path), suffixes, **kw)
    return str(caught.value)


def test_a_new_data_file_in_the_working_or_temporary_folder_is_written(work):
    for path in ("page.html", "example.com-audit/raw/homepage.HTML", str(work / "temp" / "x.txt")):
        target = output_file.check(path, output_file.PAGE)
        output_file.write_text(target, "text é")
        assert Path(path).read_text("utf-8") == "text é"


@pytest.mark.parametrize("path", ["conftest.py", "Makefile", "page", "run.sh", "page.html.js", ".bashrc", "notes.md"])
def test_only_data_endings(work, path):
    assert "must end in" in refused(path, overwrite=True)


@pytest.mark.parametrize("path", ["requirements.txt", "sub/requirements-dev.txt", "CMakeLists.txt", "CLAUDE.md", "docs/agents.md",
                                  "package.json", "pom.xml", "requirements/dev.txt", "constraints/all.txt",
                                  "AGENTS.override.md", "AGENT.md", "docs/Claude.team.md", "CODEX.md", "gemini.local.md", "QWEN.md",
                                  "requirements/ci/base.txt", "dev-requirements.txt", "mcp.json", "settings.local.json"])
def test_names_that_tools_run_or_follow(work, path):
    assert "choose another name" in refused(path, output_file.PAGE + output_file.TEXT + output_file.DATA, overwrite=True)


def test_a_link_does_not_hide_a_requirements_folder(work):
    Path("requirements").mkdir()
    os.symlink("requirements", "r")
    assert "choose another name" in refused("r/base.txt")
    for name in ("agents-guide.md", "my-agent.md", "claude.md.html", "notes.txt"):
        assert output_file.check(name, output_file.TEXT)


def test_other_folders_are_refused(work):
    for path in (work / "other" / "x.html", "../other/x.html", "~/x.html"):
        assert "outside the working folder" in refused(path, overwrite=True)
    for path in (".git/hooks/x.html", ".claude/x.txt", "a/.b/x.html", ".hidden.html"):
        assert "hidden" in refused(path, overwrite=True)


def test_links_are_never_followed(work):
    (work / "other" / "real.html").write_text("mine")
    os.symlink(work / "other" / "real.html", "link.html")
    os.symlink(work / "other" / "gone.html", "dangling.html")
    os.symlink(work / "other", "folder")
    assert "link" in refused("link.html", overwrite=True) and "link" in refused("dangling.html", overwrite=True)
    assert "outside" in refused("folder/new.html", overwrite=True)
    with pytest.raises(SystemExit):
        output_file.write_text(Path("link.html").absolute(), "page", overwrite=True)
    assert (work / "other" / "real.html").read_text() == "mine"


def test_a_link_is_not_followed_where_the_system_has_no_flag_for_it(work, monkeypatch):
    """Windows has no O_NOFOLLOW."""
    monkeypatch.delattr(output_file.os, "O_NOFOLLOW", raising=False)
    (work / "other" / "real.html").write_text("mine")
    os.symlink(work / "other" / "real.html", "link.html")
    with pytest.raises(SystemExit):
        output_file.write_text(Path("link.html").absolute(), "page", overwrite=True)
    assert (work / "other" / "real.html").read_text() == "mine"


def test_an_existing_file_needs_overwrite(work):
    Path("page.html").write_text("mine")
    assert "--overwrite" in refused("page.html")
    with pytest.raises(SystemExit):
        output_file.write_text(Path("page.html").absolute(), "page")
    assert Path("page.html").read_text() == "mine"
    output_file.write_text(output_file.check("page.html", output_file.PAGE, overwrite=True), "new", overwrite=True)
    assert Path("page.html").read_text() == "new"
    Path("folder.html").mkdir()
    assert "folder" in refused("folder.html", overwrite=True)


def test_a_working_folder_with_hidden_parents_is_fine(work, monkeypatch):
    deep = work / "other" / ".cache" / "job"
    deep.mkdir(parents=True)
    monkeypatch.chdir(deep)
    monkeypatch.setattr(output_file, "_roots", lambda: [deep.resolve()])
    assert output_file.check("page.html", output_file.PAGE).name == "page.html"


def test_the_file_system_root_is_not_a_working_folder(monkeypatch):
    monkeypatch.chdir("/")
    assert Path("/").resolve() not in output_file._roots()


def _inputs(folder: Path) -> dict[str, list[str]]:
    (folder / "crawl.json").write_text(json.dumps({"pages": [{"url": "https://a.test/", "title": "Blue widgets", "h1": "Blue"}]}))
    (folder / "drift.json").write_text(json.dumps({"url": "https://a.test/", "changes": []}))
    (folder / "draft.md").write_text("A plain sentence.\n")
    (folder / "specs.csv").write_text("name,weight\nA,1\nB,2\n")
    (folder / "in.txt").write_text("User-agent: *\nDisallow: /a\n")
    # The three page scripts must stop before they use the network, so their address does not matter.
    return {
        "fetch_page.py": ["https://a.test/"], "render_page.py": ["https://a.test/"], "crawl_site.py": ["https://a.test/"],
        "keyword_discover.py": ["--crawl", "crawl.json"], "drift_report.py": ["drift.json"],
        "content_humanize.py": ["draft.md"], "product_matrix.py": ["specs.csv", "--format", "html"],
        "agentic_fix.py": ["robots", "--file", "in.txt"],
    }


SCRIPTS = ("fetch_page.py", "render_page.py", "crawl_site.py", "keyword_discover.py", "drift_report.py",
           "content_humanize.py", "product_matrix.py", "agentic_fix.py")
OFFLINE = {"keyword_discover.py": "out.json", "drift_report.py": "out.html", "content_humanize.py": "out.md", "product_matrix.py": "out.html",
           "agentic_fix.py": "robots.txt"}


def run(script, folder, *args):
    return subprocess.run([sys.executable, str(ROOT / "scripts" / script), *_inputs(folder)[script], *args], cwd=folder,
                          capture_output=True, text=True, timeout=60)


@pytest.mark.parametrize("script", SCRIPTS)
@pytest.mark.parametrize("name", ["conftest.py", ".git/hooks/pre-commit"])
def test_every_script_uses_the_rule(tmp_path, script, name):
    proc = run(script, tmp_path, "--output", name)
    assert proc.returncode == 2 and "must end in" in proc.stderr and "Traceback" not in proc.stderr
    assert not (tmp_path / name).exists()


def test_the_json_ld_file_of_render_page_uses_the_rule(tmp_path):
    proc = run("render_page.py", tmp_path, "--json-ld-output", "setup.py")
    assert proc.returncode == 2 and "must end in" in proc.stderr and not (tmp_path / "setup.py").exists()


@pytest.mark.parametrize("script,name", OFFLINE.items())
def test_a_second_run_needs_overwrite(tmp_path, script, name):
    assert run(script, tmp_path, "--output", f"out/{name}").returncode == 0
    first = (tmp_path / "out" / name).read_text()
    assert first
    (tmp_path / "out" / name).write_text("mine")
    second = run(script, tmp_path, "--output", f"out/{name}")
    assert second.returncode == 2 and "--overwrite" in second.stderr and (tmp_path / "out" / name).read_text() == "mine"
    assert run(script, tmp_path, "--output", f"out/{name}", "--overwrite").returncode == 0
    assert (tmp_path / "out" / name).read_text() != "mine"


def test_a_start_page_is_never_replaced(work):
    assert output_file.check("public/index.html", output_file.PAGE).name == "index.html"
    Path("public").mkdir()
    Path("public/index.html").write_text("site")
    assert "start page" in refused("public/index.html", overwrite=True)


# Options that name a folder, or a file that is changed in place.
FOLDERS = {
    "capture_screenshot.py": ["https://a.test/", "--output"],
    "google_report.py": ["--type", "full", "--data", "audit.json", "--domain", "a.test", "--output-dir"],
    "shopify_crawl.py": ["https://a.test/", "--out"],
    "unlighthouse_run.py": ["https://a.test/", "--output-dir"],
}
LINKS = {"capture_screenshot.py": "a_test_desktop.png", "google_report.py": "charts",
         "shopify_crawl.py": "summary.json", "unlighthouse_run.py": "unlighthouse.config.mjs"}


@pytest.mark.parametrize("script", FOLDERS)
def test_every_output_folder_uses_the_rule(tmp_path, script):
    """Each script must stop before it uses the network, so the address does not matter."""
    (tmp_path / "audit.json").write_text("{}")
    (tmp_path / "elsewhere").mkdir()
    (tmp_path / "out").mkdir()
    os.symlink(tmp_path / "elsewhere" / "new", tmp_path / "out" / LINKS[script])
    for folder, reason in ((".git/hooks", "hidden"), ("/proc/x", "outside"), ("audit.json", "not a folder"), ("out", "link")):
        proc = subprocess.run([sys.executable, str(ROOT / "scripts" / script), *FOLDERS[script], folder], cwd=tmp_path,
                              capture_output=True, text=True, timeout=60, env={**os.environ, "HOME": str(tmp_path)})
        assert proc.returncode == 2 and reason in proc.stderr and "Traceback" not in proc.stderr, (folder, proc.stderr)
    assert not (tmp_path / ".git").exists() and not list((tmp_path / "elsewhere").iterdir())


def test_a_folder_below_the_working_folder_is_allowed(work):
    assert output_file.check_folder("a/b") == (work / "work" / "a" / "b").resolve()
    assert output_file.check_folder(".") == (work / "work").resolve()
    os.symlink(work / "other", "folder")
    with pytest.raises(output_file.OutputRefused, match="outside"):
        output_file.check_folder("folder/new")


def test_audit_score_changes_only_an_audit_file_in_place(tmp_path):
    text = json.dumps({"categories": [{"name": "Technical SEO", "score": 80}]})
    (tmp_path / "audit-data.json").write_text(text)
    (tmp_path / "package.json").write_text(text)
    os.symlink(tmp_path / "audit-data.json", tmp_path / "link.json")
    script = [sys.executable, str(ROOT / "scripts" / "audit_score.py")]
    for name in ("package.json", "link.json"):
        proc = subprocess.run([*script, name, "--write"], cwd=tmp_path, capture_output=True, text=True, timeout=60)
        assert proc.returncode == 2 and "Traceback" not in proc.stderr
    assert (tmp_path / "package.json").read_text() == text == (tmp_path / "audit-data.json").read_text()
    assert subprocess.run([*script, "audit-data.json", "--write"], cwd=tmp_path, capture_output=True, timeout=60).returncode == 0
    assert "health_score" in (tmp_path / "audit-data.json").read_text()


# Every option of a script that names a file or folder to write, and what keeps it safe. A new
# option with such a name fails the test below until it is listed here.
WRITES = {
    **{(script, "--output"): "check" for script in SCRIPTS},
    ("render_page.py", "--json-ld-output"): "check",
    ("audit_score.py", "--write"): "check",
    **{(script, options[-1]): "check_folder" for script, options in FOLDERS.items()},
    ("validate_audit_data.py", "--output-dir"): "reads only",
}


def test_no_output_option_is_forgotten():
    found = {}
    for path in [*(ROOT / "scripts").glob("*.py"), *(ROOT / "extensions").glob("*/scripts/*.py")]:
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "add_argument":
                for arg in node.args:
                    option = arg.value if isinstance(arg, ast.Constant) else ""
                    if re.search(r"^--(.*-)?(out|output|write|save|dest|export)(-(dir|file|path|folder))?$", str(option)):
                        found[path.name, option] = path.read_text("utf-8")
    assert set(found) == set(WRITES)
    for key, rule in WRITES.items():
        used = {"check": ("output_file.target_or_error(", "output_file.check("), "check_folder": ("output_file.check_folder(", "output_file.folder_or_error(")}
        assert rule == "reads only" or any(call in found[key] for call in used[rule]), key


@pytest.fixture
def places(tmp_path, monkeypatch):
    """A project below a home folder, with the real rule for the working and the temporary folder."""
    project = tmp_path / "home" / "project"
    project.mkdir(parents=True)
    monkeypatch.chdir(project)
    if os.name == "posix":  # pytest works below /tmp, which is always allowed; take that away here
        real = output_file._roots
        monkeypatch.setattr(output_file, "_roots", lambda: [r for r in real() if r != Path("/tmp").resolve()])

    def go(cwd=None, temp=None):
        for folder, use in ((cwd, monkeypatch.chdir), (temp, lambda f: monkeypatch.setattr(output_file.tempfile, "tempdir", str(f)))):
            if folder:
                full = tmp_path / "home" / folder
                full.mkdir(parents=True, exist_ok=True)
                use(full)
    return go


@pytest.mark.parametrize("folder", [
    "project/.claude", "project/.git/hooks", "project/.agents/skills", ".config/goose", ".bashrc.d", ".codex", "project/.CLAUDE/rules",
    "project/.husky", ".config/autostart", ".ssh", "project/.clinerules"])
@pytest.mark.parametrize("way", ["temp", "cwd"])
def test_control_folders_are_refused_however_they_became_a_root(places, folder, way):
    places(**{way: folder})
    name = "a.md" if way == "cwd" else str(Path(output_file.tempfile.gettempdir()) / "a.md")
    with pytest.raises(output_file.OutputRefused):
        output_file.check(name, output_file.TEXT)
    with pytest.raises(output_file.OutputRefused):
        output_file.check_folder(os.path.dirname(name) or ".")
    with pytest.raises(output_file.OutputRefused):
        output_file.check_folder(".", roots=[Path.home(), Path(os.getcwd()).resolve()]) if way == "cwd" else output_file.check(name, output_file.TEXT)


def test_a_hidden_temporary_folder_gets_no_exception(places):
    places(temp="project/.notes")
    with pytest.raises(output_file.OutputRefused, match="hidden"):
        output_file.check(".notes/a.md", output_file.TEXT)


def test_normal_hidden_places_still_work(places):
    places(temp=".cache/job/tmp")
    assert output_file.check(str(Path(output_file.tempfile.gettempdir()) / "a.md"), output_file.TEXT)
    places(cwd="project/.claude/worktrees/fix-1")  # a whole copy of the project
    assert output_file.check("a.md", output_file.TEXT) and output_file.check_folder("out")
    with pytest.raises(output_file.OutputRefused):
        output_file.check(".claude/rules/a.md", output_file.TEXT)


def test_unlighthouse_without_a_folder_checks_the_temporary_folder(tmp_path):
    (tmp_path / ".claude").mkdir()
    proc = subprocess.run([sys.executable, str(ROOT / "scripts" / "unlighthouse_run.py"), "https://a.test/"], cwd=tmp_path,
                          capture_output=True, text=True, timeout=60, env={**os.environ, "TMPDIR": str(tmp_path / ".claude")})
    assert proc.returncode == 2 and not list((tmp_path / ".claude").iterdir())
