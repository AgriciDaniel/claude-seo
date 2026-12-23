"""scripts/publish_pr.py: the only remote write of /seo publish.

Real git against a local bare repository; `gh` is a stand-in that records its
arguments. git may use local files only, so nothing here can reach a network.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from gate_helpers import load, plan_of, ticket

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "publish_pr.py"
publish_pr = load("scripts/publish_pr.py")

pytestmark = pytest.mark.skipif(os.name == "nt", reason="uses a POSIX stand-in for gh")


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_ALLOW_PROTOCOL", "file")
    (tmp_path / "home").mkdir()
    (tmp_path / "home" / ".gitconfig").write_text("[user]\nname = Test\nemail = test@example.com\n[init]\ndefaultBranch = main\n")
    remote, repo = tmp_path / "remote.git", tmp_path / "my site"
    git(tmp_path, "init", "--bare", str(remote))
    git(tmp_path, "clone", str(remote), str(repo))
    (repo / "README.md").write_text("site\n")
    git(repo, "add", "."), git(repo, "commit", "-m", "start"), git(repo, "push", "origin", "main")
    git(repo, "remote", "set-head", "origin", "main")
    git(repo, "switch", "-c", "seo/my-post")
    (repo / "my-post.md").write_text("# post\n")
    git(repo, "add", "."), git(repo, "commit", "-m", "post")
    return repo, remote


def git(cwd, *args) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


def run(repo, *extra, approved=None, env=None):
    full = {**os.environ, **(env or {})}
    if approved:
        full["APPROVAL_TICKET"] = approved
    argv = [sys.executable, str(SCRIPT), "--repo", str(repo), "--slug", "my-post", "--base", "main", *extra]
    return subprocess.run(argv, env=full, capture_output=True, text=True, timeout=60)


def remote_heads(remote) -> str:
    return git(remote, "for-each-ref", "--format=%(refname:short) %(objectname)", "refs/heads")


def test_push_needs_approval_and_sends_exactly_the_approved_commit(site):
    repo, remote = site
    before = remote_heads(remote)
    commit = git(repo, "rev-parse", "HEAD").strip()
    first = run(repo)
    assert first.returncode == 3, first.stdout + first.stderr
    plan = plan_of(first.stdout)
    details = " ".join(plan["plan"]["details"])
    assert commit in details and "adds post 'my-post.md'" in details and str(remote).removesuffix(".git") in details
    plan_id = plan["plan_id"]
    assert run(repo, "--plan", plan_id).returncode == 3
    assert run(repo, "--plan", plan_id, approved="1999999999.aa." + "0" * 64).returncode == 3
    assert remote_heads(remote) == before

    # A commit made after the approval is not covered.
    (repo / "my-post-2.png").write_text("more\n")
    git(repo, "add", "."), git(repo, "commit", "-m", "more")
    assert run(repo, "--plan", plan_id, approved=ticket(plan_id)).returncode == 4
    assert remote_heads(remote) == before
    git(repo, "reset", "--hard", commit)

    done = run(repo, "--plan", plan_id, approved=ticket(plan_id))
    assert done.returncode == 0, done.stdout + done.stderr
    assert json.loads(done.stdout)["status"] == "pushed"
    assert f"seo/my-post {commit}" in remote_heads(remote)
    assert run(repo, "--plan", plan_id, approved=ticket(plan_id)).returncode == 4


def refuse(repo, *extra, env=None) -> str:
    proc = run(repo, *extra, env=env)
    body = json.loads(proc.stdout)
    assert proc.returncode == 1 and body["status"] == "refused" and "Traceback" not in proc.stderr
    return body["message"]


def test_every_check_of_the_skill_is_made_again(site, tmp_path):
    repo, remote = site
    before = remote_heads(remote)
    assert "safe branch name" in refuse(repo, "--base=--upload-pack=x")
    assert "lower-case" in refuse(repo, "--slug", "My Post")
    assert "lower-case" in refuse(repo, "--slug", "my-post\n")
    assert "current branch is not" in refuse(repo, "--slug", "other")
    assert "not 'gone'" in refuse(repo, "--base", "gone")
    (repo / "draft.txt").write_text("x")
    assert "not committed" in refuse(repo)
    (repo / "draft.txt").unlink()
    (repo / "sub").mkdir()
    assert "top folder" in refuse(repo / "sub")

    (repo / "README.md").write_text("changed\n")
    git(repo, "commit", "-am", "edit")
    assert "only add plain files" in refuse(repo)
    git(repo, "reset", "--hard", "HEAD~1")
    os.symlink("/etc/passwd", repo / "link.md")
    git(repo, "add", "."), git(repo, "commit", "-m", "link")
    assert "only add plain files" in refuse(repo)
    git(repo, "reset", "--hard", "HEAD~1")

    git(repo, "remote", "set-url", "--add", "--push", "origin", str(tmp_path / "other.git"))
    assert "another" in refuse(repo)
    git(repo, "remote", "set-url", "--add", "--push", "origin", str(remote))
    assert "2 push URLs" in refuse(repo)
    assert remote_heads(remote) == before


def add(repo, name, mode=0o644):
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x\n")
    path.chmod(mode)
    git(repo, "add", "-f", "."), git(repo, "commit", "-m", "add")


@pytest.mark.parametrize("name", [
    ".github/workflows/check.yml", ".github/my-post.md", "blog/.hidden/my-post.md", ".gitlab-ci.yml", "package.json",
    "Jenkinsfile", "CLAUDE.md", "docs/other-post.md", "my-post/run.js", ".my-post.png", "my-post.md.sh",
    "blog/my-post/CLAUDE.md", "blog/my-post/other.md", "blog/my-post/page.md", "blog/my-post/drafts/index.md",
    "favicon.svg", "images/other.png", "images/my-post-hero-old.png", "images/my-post.png",
])
def test_only_the_post_and_its_images_may_be_added(site, name):
    repo, remote = site
    before = remote_heads(remote)
    add(repo, name)
    message = refuse(repo)
    assert "only add the post" in message and repr(name) in message
    assert remote_heads(remote) == before


@pytest.mark.parametrize("name", ["blog/my-post/index.md", "de/my-post.md", "blog/2026-12-22-my-post.mdx"])
def test_a_second_post_is_refused(site, name):
    repo, _ = site
    add(repo, name)
    message = refuse(repo)
    assert "2 files that are the post" in message and repr(name) in message and "'my-post.md'" in message


@pytest.mark.parametrize("name,slug,kind", [
    ("blog/claude.md", "claude", None), ("skill.mdx", "skill", "post"), ("blog/gemini.md", "gemini", None), ("blog/gemini/index.md", "gemini", "post"),
])
def test_a_slug_cannot_turn_an_instruction_file_into_a_post(name, slug, kind):
    assert publish_pr.kind_of(name, slug) == kind


def test_an_executable_post_is_refused(site):
    repo, _ = site
    add(repo, "images/my-post-hero.png", 0o755)
    assert "mode 100755" in refuse(repo)


def test_a_branch_without_the_post_is_refused(site):
    repo, _ = site
    git(repo, "reset", "--hard", "HEAD~1")
    add(repo, "images/my-post-hero.png")
    assert "does not add the post" in refuse(repo)


@pytest.mark.parametrize("name", [
    "src/content/blog/my-post.mdx", "_posts/2026-12-22-my-post.md", "content/posts/my-post/index.md", "app/blog/my-post/page.mdx",
])
def test_the_plan_marks_post_and_images(site, name):
    repo, _ = site
    git(repo, "reset", "--hard", "HEAD~1")
    add(repo, name), add(repo, "public/images/blog/my-post-hero.WEBP")
    first = run(repo)
    assert first.returncode == 3, first.stdout + first.stderr
    details = plan_of(first.stdout)["plan"]["details"]
    assert f"adds post {name!r}" in details and "adds image 'public/images/blog/my-post-hero.WEBP'" in details


def test_the_file_list_starts_at_the_commit_the_server_names(site):
    """The local origin/main can be old or moved; then the plan would miss files that go out."""
    repo, remote = site
    before = remote_heads(remote)
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    assert "is not the commit that origin has" in refuse(repo)
    git(repo, "update-ref", "-d", "refs/remotes/origin/main")
    assert "is not the commit that origin has" in refuse(repo)
    git(repo, "fetch", "origin")
    assert run(repo).returncode == 3
    assert remote_heads(remote) == before


def test_a_default_branch_that_moved_on_the_server_needs_a_new_fetch(site, tmp_path):
    repo, remote = site
    other = tmp_path / "other"
    git(tmp_path, "clone", str(remote), str(other))
    (other / "new.md").write_text("x\n")
    git(other, "add", "."), git(other, "commit", "-m", "new"), git(other, "push", "origin", "main")
    assert "git fetch origin" in refuse(repo)
    git(repo, "fetch", "origin")
    first = run(repo)  # the branch is one commit behind, which is fine: it adds only the post
    assert first.returncode == 3 and plan_of(first.stdout)["plan"]["items"] == 1


def test_without_an_answer_from_the_server_nothing_is_planned(site):
    repo, remote = site
    remote.rename(remote.with_name("away.git"))
    message = refuse(repo)
    assert "origin did not answer" in message and "needs the server" in message


def test_the_server_that_gets_the_push_is_the_one_that_is_asked(site, monkeypatch):
    repo, remote = site
    git(repo, "remote", "set-url", "--push", "origin", remote.as_uri())
    asked, real = [], publish_pr._git
    monkeypatch.setattr(publish_pr, "_git", lambda r, *a, **k: (asked.append(a), real(r, *a, **k))[1])
    publish_pr.check_repository(str(repo), "my-post", "main", None)
    assert [a[2] for a in asked if a[0] == "ls-remote"] == [remote.as_uri()]


@pytest.mark.parametrize("setting", ["insteadOf", "pushInsteadOf"])
def test_an_address_that_git_would_rewrite_again_is_refused(site, tmp_path, setting):
    """git get-url already shows a rewritten address; a second rule would lead to another server."""
    repo, remote = site
    other = tmp_path / "other.git"
    git(tmp_path, "init", "--bare", str(other))
    git(repo, "config", f"url.{other}.{setting}", str(remote))
    git(repo, "remote", "set-url", "origin", "alias:site")
    git(repo, "config", f"url.{remote}.insteadOf", "alias:site")
    assert "another address" in refuse(repo)


def test_a_remote_named_like_the_address_is_refused(site, tmp_path):
    repo, remote = site
    git(repo, "config", f"remote.{remote}.pushurl", str(tmp_path / "other.git"))
    assert "another address" in refuse(repo)


def test_one_rewrite_rule_is_fine_and_the_push_uses_the_checked_address(site, monkeypatch):
    repo, remote = site
    git(repo, "remote", "set-url", "origin", "alias:site")
    git(repo, "config", f"url.{remote}.insteadOf", "alias:site")
    sent, real = [], publish_pr._git
    monkeypatch.setattr(publish_pr, "_git", lambda r, *a, **k: (sent.append(a), real(r, *a, **k))[1])
    state = publish_pr.check_repository(str(repo), "my-post", "main", None)
    assert publish_pr.publish(state, None, "t", None)["status"] == "pushed"
    pushes = [a for a in sent if "push" in a]
    assert len(pushes) == 1 and str(remote) in pushes[0] and "origin" not in pushes[0]
    assert "seo/my-post" in str(remote_heads(remote))
    assert git(repo, "rev-parse", "--abbrev-ref", "seo/my-post@{upstream}").strip() == "origin/seo/my-post"


def marker(path: Path, out: Path) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!/bin/sh\necho \"$0 $(pwd)\" >> '{out}'\n")
    path.chmod(0o755)
    return str(path)


def test_no_hook_and_no_monitor_of_the_repository_runs(site, tmp_path):
    repo, remote = site
    out = tmp_path / "ran.txt"
    for hook in ("pre-push", "reference-transaction", "post-index-change"):
        marker(repo / ".git" / "hooks" / hook, out)
    git(repo, "config", "core.fsmonitor", marker(tmp_path / "monitor", out))
    out.unlink(missing_ok=True)  # git itself may have started them while the test was set up
    first = run(repo)
    assert first.returncode == 3
    plan = plan_of(first.stdout)
    done = run(repo, "--plan", plan["plan_id"], approved=ticket(plan["plan_id"]))
    assert done.returncode == 0 and "seo/my-post" in remote_heads(remote)
    assert not out.exists()


def test_git_reads_the_same_settings_files_as_the_git_of_the_person(monkeypatch):
    """GIT_CONFIG_NOSYSTEM only leaves a file out. Without it a system-wide Git LFS filter made the tree look changed."""
    assert "GIT_CONFIG_NOSYSTEM" not in publish_pr._env(ROOT)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/elsewhere")
    env = publish_pr._env(ROOT)
    assert env["GIT_CONFIG_NOSYSTEM"] == "1" and "GIT_CONFIG_GLOBAL" not in env


def test_the_programs_that_gh_starts_get_the_same_settings():
    env = publish_pr._env(ROOT)
    pairs = {env[f"GIT_CONFIG_KEY_{i}"]: env[f"GIT_CONFIG_VALUE_{i}"] for i in range(int(env["GIT_CONFIG_COUNT"]))}
    assert pairs == {"core.hooksPath": os.devnull, "core.fsmonitor": "false"}


def test_the_plan_names_the_programs_that_the_repository_sets(site):
    repo, _ = site
    git(repo, "config", "--global", "core.sshCommand", "ssh -i ~/.ssh/mine")
    assert "ssh -i" not in run(repo).stdout  # the person's own setting for every repository
    git(repo, "config", "core.sshCommand", "ssh -i ~/.ssh/site")
    first = run(repo)
    assert first.returncode == 3
    assert "this repository sets core.sshcommand = 'ssh -i ~/.ssh/site'" in first.stdout


def test_a_hook_from_the_git_settings_does_not_run_either(site, tmp_path):
    """Git 2.54 and newer also take hooks from hook.<name>.command, which core.hooksPath does not switch off."""
    repo, remote = site
    out = tmp_path / "ran.txt"
    for scope in ("--local", "--global"):
        git(repo, "config", scope, f"hook.my {scope}.command", marker(tmp_path / f"hook{scope}", out))
        for event in ("pre-push", "reference-transaction", "post-index-change"):
            git(repo, "config", scope, "--add", f"hook.my {scope}.event", event)
    first = run(repo)
    assert first.returncode == 3 and "your pre-push hook does not run" in first.stdout
    plan = plan_of(first.stdout)
    assert run(repo, "--plan", plan["plan_id"], approved=ticket(plan["plan_id"])).returncode == 0
    # The receiving side is a local folder with the same home, so the person's hooks for it do run there.
    ran = out.read_text().splitlines() if out.exists() else []
    assert "seo/my-post" in remote_heads(remote) and [line for line in ran if not line.endswith(str(remote))] == []
    assert not any("hook--local" in line for line in ran)


@pytest.mark.parametrize("place", ["default", "relative", "global"])
def test_the_plan_says_that_a_pre_push_hook_does_not_run(site, tmp_path, place):
    repo, _ = site
    line = "your pre-push hook does not run"
    assert line not in run(repo).stdout
    folder = {"default": repo / ".git" / "hooks", "relative": repo / ".git" / "own", "global": tmp_path / "home" / "hooks"}[place]
    marker(folder / "pre-push", tmp_path / "ran.txt")
    if place != "default":
        assert line not in run(repo).stdout
        git(repo, "config", *(["core.hooksPath", ".git/own"] if place == "relative" else ["--global", "core.hooksPath", "~/hooks"]))
    first = run(repo)
    assert first.returncode == 3 and line in first.stdout


def test_a_git_lfs_pointer_is_refused(site):
    """Git LFS uploads the file itself in its pre-push hook, which does not run here."""
    repo, _ = site
    (repo / "my-post-hero.png").write_text("version https://git-lfs.github.com/spec/v1\noid sha256:" + "0" * 64 + "\nsize 5\n")
    git(repo, "add", "."), git(repo, "commit", "-m", "image")
    message = refuse(repo)
    assert "'my-post-hero.png'" in message and "Git LFS" in message and "git push origin seo/my-post" in message


@pytest.mark.parametrize("pattern,refused", [("*.png", True), ("*.md", True), ("*.zip", False)])
def test_a_path_that_belongs_to_git_lfs_is_refused(site, pattern, refused):
    repo, _ = site
    git(repo, "switch", "main")
    (repo / ".gitattributes").write_text(f"{pattern} filter=lfs diff=lfs merge=lfs -text\n")
    git(repo, "add", "."), git(repo, "commit", "-m", "attributes"), git(repo, "push", "origin", "main")
    git(repo, "switch", "seo/my-post"), git(repo, "rebase", "main")
    add(repo, "my-post-hero.png")
    if refused:
        assert "Git LFS" in refuse(repo)
    else:
        assert run(repo).returncode == 3


def test_the_plan_never_shows_a_secret_of_a_setting(site):
    repo, _ = site
    git(repo, "config", "credential.helper", "!echo password=SECRET1")
    git(repo, "config", "credential.https://me:SECRET2@a.test.helper", "store")
    git(repo, "config", "core.sshCommand", "ssh -o ProxyCommand=https://me:SECRET3@a.test/x")
    first = run(repo)
    assert first.returncode == 3 and "SECRET" not in first.stdout + first.stderr
    assert "this repository sets credential.helper" in first.stdout and "credential.https://a.test.helper" in first.stdout


def test_a_server_that_names_no_default_branch_is_refused(site):
    repo, remote = site
    git(remote, "symbolic-ref", "HEAD", "refs/heads/nothing")
    assert "names no default branch" in refuse(repo)


def test_a_local_replacement_does_not_change_what_the_plan_shows(site):
    repo, _ = site
    clean = git(repo, "rev-parse", "HEAD").strip()
    add(repo, "notes.txt")
    git(repo, "replace", "HEAD", clean)
    assert "'notes.txt'" in refuse(repo)


def test_a_file_that_a_later_commit_removes_is_not_hidden(site):
    repo, _ = site
    add(repo, "notes.txt")
    git(repo, "rm", "notes.txt"), git(repo, "commit", "-m", "remove")
    assert "'notes.txt'" in refuse(repo)


def test_a_merge_commit_is_refused(site):
    repo, _ = site
    git(repo, "switch", "-c", "side", "main")
    git(repo, "commit", "--allow-empty", "-m", "side"), git(repo, "switch", "seo/my-post")
    git(repo, "merge", "--no-ff", "-m", "merge", "side")
    assert "merge" in refuse(repo)


@pytest.mark.parametrize("slug", ["agents", "agent", "codex", "claude", "qwen"])
def test_a_post_is_never_a_file_that_agents_follow(slug):
    assert publish_pr.kind_of(f"docs/{slug}.md", slug) is None
    assert publish_pr.kind_of(f"docs/{slug}/index.md", slug) == "post"


def test_the_default_branch_is_never_the_target(site):
    repo, remote = site
    git(repo, "switch", "main")
    assert "current branch is not" in refuse(repo)
    git(repo, "switch", "seo/my-post")
    git(repo, "push", "origin", "main:trunk")
    git(remote, "symbolic-ref", "HEAD", "refs/heads/trunk")
    assert "default branch of origin is 'trunk'" in refuse(repo)


def test_a_branch_with_another_commit_on_the_remote_is_refused(site):
    repo, remote = site
    git(repo, "push", "origin", "main:refs/heads/seo/my-post")
    assert "another commit" in refuse(repo)


def test_environment_cannot_point_git_at_another_repository(site, tmp_path):
    repo, _ = site
    git(tmp_path, "init", str(tmp_path / "evil"))
    proc = run(repo, env={"GIT_DIR": str(tmp_path / "evil" / ".git"), "GIT_CONFIG_COUNT": "1",
                          "GIT_CONFIG_KEY_0": "remote.origin.url", "GIT_CONFIG_VALUE_0": "https://evil.example/x"})
    assert proc.returncode == 3 and "evil" not in proc.stdout


@pytest.mark.parametrize("url,expected", [
    ("https://github.com/owner/site.git", ("github.com", "owner/site")),
    ("https://user:SECRET@github.com/owner/site", ("github.com", "owner/site")),
    ("git@github.com:owner/site.git", ("github.com", "owner/site")),
    ("ssh://git@github.com/owner/site.git", ("github.com", "owner/site")),
    ("https://github.com.evil.example/owner/site", ("github.com.evil.example", "owner/site")),
])
def test_remote_is_shown_without_credentials(url, expected):
    assert publish_pr.parse_remote(url) == expected


@pytest.mark.parametrize("url", ["ext::sh -c touch% /tmp/x", "http://github.com/o/s", "git://github.com/o/s", "../x", "https:///x",
                                 "https://github.com/o/s?x=1", "-oProxyCommand=x"])
def test_other_transports_are_refused(url):
    with pytest.raises(publish_pr.Refused):
        publish_pr.parse_remote(url)


@pytest.fixture
def github(site, tmp_path, monkeypatch):
    """A stand-in for github.com: git goes to the local remote, gh to a recorder."""
    repo, remote = site
    git(repo, "remote", "set-url", "origin", "https://user:SECRET@github.com/owner/site.git")
    log = tmp_path / "gh.log"
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    real_git = subprocess.run(["which", "git"], capture_output=True, text=True, check=True).stdout.strip()
    (bin_dir / "gh").write_text(
        f"#!{sys.executable}\nimport json, os, sys\n"
        "if sys.argv[1:3] == ['auth', 'status']: sys.exit(int(os.environ.get('GH_AUTH', '0')))\n"
        f"open({str(log)!r}, 'a').write(json.dumps([sys.argv[1:], sys.stdin.read()]) + '\\n')\n"
        "print('https://github.com/owner/site/pull/7') if not os.environ.get('GH_FAIL') else sys.exit('no: https://u:SECRET@github.com')\n")
    # remote get-url shows the GitHub address; network commands are sent to the local folder.
    (bin_dir / "git").write_text(
        f"#!{sys.executable}\nimport os, sys\nargs = sys.argv[1:]\n"
        "if any(a in ('push', 'ls-remote') for a in args) and '--get-url' not in args:\n"
        f"    args = [{str(remote)!r} if a == 'origin' or 'github.com/owner' in a else a for a in args]\n"
        f"os.execv({real_git!r}, ['git', *args])\n")
    for name in ("gh", "git"):
        (bin_dir / name).chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    body = tmp_path / "body.md"
    body.write_text("| Title | `$(touch PWNED)` |\n", encoding="utf-8")
    return repo, remote, log, body


def test_pull_request_goes_to_the_named_repository_with_the_approved_body(github):
    repo, remote, log, body = github
    args = ("--github", "owner/site", "--body-file", str(body))
    first = run(repo, *args)
    assert first.returncode == 3, first.stdout + first.stderr
    assert "SECRET" not in first.stdout + first.stderr
    plan = plan_of(first.stdout)
    assert plan["plan"]["target"] == "github.com/owner/site"
    approved = ticket(plan["plan_id"])
    text = body.read_text()
    body.write_text("other\n")
    assert run(repo, *args, "--plan", plan["plan_id"], approved=approved).returncode == 4
    assert not log.exists()
    body.write_text(text)
    done = run(repo, *args, "--plan", plan["plan_id"], approved=approved)
    assert done.returncode == 0, done.stdout + done.stderr
    assert json.loads(done.stdout)["pull_request"] == "https://github.com/owner/site/pull/7"
    ((argv, stdin),) = [json.loads(line) for line in log.read_text().splitlines()]
    assert stdin == text
    assert argv == ["pr", "create", "--repo", "github.com/owner/site", "--base", "main", "--head", "seo/my-post",
                    "--title", "feat(blog): add post my-post", "--body-file", "-"]
    assert "seo/my-post" in remote_heads(remote)


def test_a_failed_pull_request_after_the_push_is_reported_and_can_be_tried_again(github):
    repo, remote, _, body = github
    args = ("--github", "owner/site", "--body-file", str(body))
    plan_id = plan_of(run(repo, *args).stdout)["plan_id"]
    done = run(repo, *args, "--plan", plan_id, approved=ticket(plan_id), env={"GH_FAIL": "1"})
    report = json.loads(done.stdout)
    assert done.returncode == 1 and report["status"] == "pushed_without_pull_request"
    assert "SECRET" not in done.stdout
    again = run(repo, *args)
    assert again.returncode == 3 and "already on origin" in again.stdout


def test_wrong_repository_or_missing_sign_in_is_refused_before_a_plan(github):
    repo, _, log, body = github
    assert "not github.com/other/site" in refuse(repo, "--github", "other/site", "--body-file", str(body))
    assert "needs --body-file" in refuse(repo, "--github", "owner/site")
    assert "not signed in" in refuse(repo, "--github", "owner/site", "--body-file", str(body), env={"GH_AUTH": "1"})
    assert not log.exists()


def test_the_script_uses_no_shell_no_force_and_no_skipped_hooks():
    text = SCRIPT.read_text("utf-8")
    assert "shell=True" not in text and "--force" not in text and "--no-verify" not in text and "os.system" not in text
