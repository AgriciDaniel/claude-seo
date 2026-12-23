#!/usr/bin/env python3
"""
Push one checked blog branch and open its Pull Request, after approval.

This is the only remote write of /seo publish. The script checks the site
repository again, makes a plan that names the remote, the commit and every file,
and stops (exit 3). It pushes only after a person approved that plan
(scripts/approval_gate.py), and then pushes exactly the approved commit.

Usage:
    python publish_pr.py --repo /path/to/site --slug my-post --base main
    python publish_pr.py --repo /path/to/site --slug my-post --base main \\
        --github owner/name --body-file /path/to/pr-body.md

Without --github it pushes the branch and opens no Pull Request.
Needs git, and gh for the Pull Request. Both run without a shell.
"""

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import approval_gate  # noqa: E402
import output_file  # noqa: E402

SLUG_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
BASE_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._/-]*")
GITHUB_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9._-]+")
SCP_RE = re.compile(r"(?:[^@/:\s]+@)?([A-Za-z0-9.-]+):(?!/?/)(\S+)")
MAX_BODY_BYTES = 60_000  # GitHub takes 65,536 characters
POST_SUFFIXES = (".md", ".mdx")
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".svg")  # the list in skills/seo-publish
FOLDER_PAGES = ("index.md", "index.mdx", "page.mdx")
# Switched off for every git call: programs that the repository could start without a word in the plan.
QUIET = (("core.hooksPath", os.devnull), ("core.fsmonitor", "false"))
# Programs that a repository may set for good reasons, such as an SSH key per site. The plan names them.
PROGRAM_KEYS = (r"^(core\.(sshcommand|gitproxy|askpass|alternaterefscommand)|credential\.(.*\.)?helper|gpg\.(.*\.)?program"
                r"|remote\..*\.(vcs|uploadpack|receivepack)|filter\..*\.(clean|process))$")
DATE_PREFIX_RE = re.compile(r"\d{4}-\d{2}-\d{2}-")


class Refused(Exception):
    """A check failed, so nothing was sent."""


def _env(cwd: Path) -> dict[str, str]:
    """The environment without variables that point git at another repository, and with every hook off."""
    drop = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_NAMESPACE", "GIT_OBJECT_DIRECTORY",
            "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_COMMON_DIR", "GH_REPO", "GH_HOST")
    env = {k: v for k, v in os.environ.items() if k not in drop and (not k.startswith("GIT_CONFIG") or k == "GIT_CONFIG_NOSYSTEM")}
    env["GIT_TERMINAL_PROMPT"] = "0"
    # Show the commits as they are sent: a local replacement or graft changes only what this machine sees.
    env["GIT_NO_REPLACE_OBJECTS"] = "1"
    env["GIT_GRAFT_FILE"] = os.devnull
    # Newer Git also takes hooks from its settings (hook.<name>.command); core.hooksPath does not cover those.
    found = subprocess.run(["git", "config", "-z", "--name-only", "--get-regexp", r"^hook\..*\.command$"],
                           cwd=cwd, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
    names = {key.removesuffix(".command") for key in os.fsdecode(found.stdout).split("\0") if key}
    settings = [*QUIET, *((f"{name}.enabled", "false") for name in sorted(names))]
    # Variables reach the git that gh starts too. Git before 2.31 ignores them; it has no such hooks.
    env["GIT_CONFIG_COUNT"] = str(len(settings))
    for i, (key, value) in enumerate(settings):
        env[f"GIT_CONFIG_KEY_{i}"], env[f"GIT_CONFIG_VALUE_{i}"] = key, value
    return env


def _run(command: list[str], cwd: Path, timeout: int, stdin: bytes | None = None) -> subprocess.CompletedProcess:
    settings = [part for key, value in QUIET for part in ("-c", f"{key}={value}")] if command[0] == "git" else []
    try:
        return subprocess.run(
            [command[0], *settings, *command[1:]], cwd=cwd, env=_env(cwd), input=stdin if stdin is not None else b"",
            capture_output=True, timeout=timeout,
        )
    except FileNotFoundError:
        raise Refused(f"{command[0]} is not installed") from None
    except subprocess.TimeoutExpired:
        raise Refused(f"{command[0]} {command[1]} gave no answer in {timeout} seconds") from None


def _text(raw: bytes) -> str:
    """Command output with any user:password@ in a URL removed."""
    return re.sub(r"(\w+://)[^/@\s]+@", r"\1", raw.decode("utf-8", "replace")).strip()


def _git(repo: Path, *args: str, timeout: int = 60) -> str:
    proc = _run(["git", *args], repo, timeout)
    if proc.returncode:
        raise Refused(f"git {args[0]} failed: {_text(proc.stderr) or 'no message'}")
    return proc.stdout.decode("utf-8", "surrogateescape")


def own_programs(repo: Path) -> list[str]:
    """Programs that the settings of this repository, not of the person, start during git calls."""
    found = _run(["git", "config", "-z", "--show-scope", "--get-regexp", PROGRAM_KEYS], repo, 60)
    if found.returncode not in (0, 1):
        raise Refused(f"git config failed (Git 2.26 or newer is needed): {_text(found.stderr) or 'no message'}")
    fields = found.stdout.decode("utf-8", "replace").split("\0")
    own = [item.partition("\n") for scope, item in zip(fields[::2], fields[1::2]) if scope in ("local", "worktree")]
    # A credential helper can hold a password, so only its name is shown.
    return [_text((key if key.startswith("credential.") else f"{key} = {value!r}").encode()) for key, _, value in own]


def has_pre_push_hook(repo: Path) -> bool:
    """Whether a plain git push of this person would run a pre-push hook here."""
    found = _run(["git", "config", "-z", "--show-scope", "--get-regexp", r"^(core\.hookspath|hook\..*\.event)$"], repo, 60)
    fields = os.fsdecode(found.stdout).split("\0")
    folder = os.path.join(_git(repo, "rev-parse", "--git-common-dir").rstrip("\n"), "hooks")
    for scope, item in zip(fields[::2], fields[1::2]):
        key, _, value = item.partition("\n")
        if key != "core.hookspath" and value == "pre-push":
            return True
        if key == "core.hookspath" and scope != "command":  # "command" is our own setting
            folder = os.path.expanduser(value)
    hook = repo / folder / "pre-push"
    return hook.is_file() and os.access(hook, os.X_OK)


def refuse_lfs(repo: Path, branch: str, blobs: dict[str, str]) -> None:
    """Git LFS uploads files in its pre-push hook. Without it only a pointer would arrive, and the site would break."""
    marks = _git(repo, "check-attr", "-z", "filter", "--", *blobs).split("\0")
    in_lfs = {name for name, value in zip(marks[::3], marks[2::3]) if value == "lfs"}
    for name, blob in blobs.items():
        if name in in_lfs or _git(repo, "cat-file", "blob", blob).startswith("version https://git-lfs.github.com/spec/v1"):
            raise Refused(f"{name!r} is kept in Git LFS, and this script runs no hooks, so Git LFS would not upload it. "
                          f"Push this branch by hand: git push origin {branch}")


def check_address(repo: Path, address: str) -> None:
    """Refuse an address that git would replace by another one, for reading or for pushing."""
    same = _text(_run(["git", "ls-remote", "--get-url", address], repo, 60).stdout) == _text(address.encode())
    # --get-url does not know the rules that count for a push only, so read those too.
    rules = _run(["git", "config", "-z", "--get-regexp", r"^(url\..*\.(push)?insteadof|remote\..*)$"], repo, 60)
    if rules.returncode not in (0, 1):
        raise Refused(f"git config failed: {_text(rules.stderr) or 'no message'}")
    for rule in filter(None, rules.stdout.decode("utf-8", "surrogateescape").split("\0")):
        key, _, value = rule.partition("\n")
        same = same and not (address.startswith(value) if key.startswith("url.") else key.startswith(f"remote.{address}."))
    if not same:
        raise Refused("the Git settings lead the address of origin on to another address (url.*.insteadOf, "
                      "pushInsteadOf or a remote with that name). Remove that setting")


def parse_remote(url: str) -> tuple[str, str]:
    """(host, path) of a remote, without credentials. Raises Refused for other transports."""
    if url.startswith(("https://", "ssh://", "file://")):
        parts = urlsplit(url)
        if parts.query or parts.fragment:
            raise Refused("the URL of origin has a query or a fragment")
        host, path = parts.hostname or "", parts.path
    elif os.path.isabs(url):
        host, path = "", url
    elif match := SCP_RE.fullmatch(url):
        host, path = match.groups()
    else:
        raise Refused("origin must use https, ssh or a local path")
    if not url.startswith("file://") and not os.path.isabs(url):
        if not host:
            raise Refused("the URL of origin has no host")
        path = path.strip("/")
    return host.lower(), path.removesuffix(".git")


def kind_of(name: str, slug: str) -> str | None:
    """"post" or "image" for a file that /seo publish may add, else None.

    The post is `<slug>.md` or `<slug>.mdx`, with or without a date in front, or the page file
    of a folder with that name. An image has the name that the skill gives it. Everything else
    (CI workflows, package files, dot folders, scripts, CLAUDE.md) can run or change how tools
    work, so it is not part of a blog post.
    """
    *folders, file = name.split("/")
    if any(part.startswith(".") for part in (*folders, file)) or output_file.INSTRUCTION_RE.fullmatch(file.lower()):
        return None
    stem, suffix = os.path.splitext(file)
    if suffix.lower() in IMAGE_SUFFIXES:
        return "image" if re.fullmatch(rf"{re.escape(slug)}-(?:hero|[0-9]+)", stem) else None
    if file in FOLDER_PAGES:
        stem = folders[-1] if folders else stem
    elif suffix.lower() not in POST_SUFFIXES:
        return None
    return "post" if DATE_PREFIX_RE.sub("", stem, count=1) == slug else None


def check_repository(repo_arg: str, slug: str, base: str, github: str | None) -> dict:
    """Check everything the skill checked, against the state of the repository now."""
    if len(slug) > 80 or not SLUG_RE.fullmatch(slug):
        raise Refused("--slug must be lower-case words joined by hyphens, at most 80 characters")
    if len(base) > 100 or ".." in base or not BASE_RE.fullmatch(base):
        raise Refused("--base is not a safe branch name")
    if github is not None and (".." in github or not GITHUB_RE.fullmatch(github)):
        raise Refused("--github must be owner/name")
    branch = f"seo/{slug}"
    if base == branch:
        raise Refused("the branch is the default branch")

    given = Path(repo_arg)
    if not given.is_dir():
        raise Refused(f"no such folder: {repo_arg}")
    repo = Path(_git(given, "rev-parse", "--show-toplevel").rstrip("\n")).resolve()
    if repo != given.resolve():
        raise Refused(f"--repo must be the top folder of the repository: {repo}")

    head = _git(repo, "symbolic-ref", "--quiet", "HEAD").strip()
    if head != f"refs/heads/{branch}":
        raise Refused(f"the current branch is not {branch}")
    if _git(repo, "status", "--porcelain", "--ignore-submodules=dirty").strip():
        raise Refused("the working tree has changes that are not committed")

    push_urls = _git(repo, "remote", "get-url", "--push", "--all", "origin").splitlines()
    if len(push_urls) != 1:
        raise Refused(f"origin has {len(push_urls)} push URLs; exactly 1 is allowed")
    remote = parse_remote(push_urls[0])
    if parse_remote(_git(repo, "remote", "get-url", "origin").strip()) != remote:
        raise Refused("origin fetches from one repository and pushes to another")
    host, path = remote
    if github and (host != "github.com" or path.lower() != github.lower()):
        raise Refused(f"origin is {host}/{path}, not github.com/{github}")

    check_address(repo, push_urls[0])

    # The server says where the default branch is. The local origin/<base> can be old or point
    # elsewhere, and then the list below would miss files that go out with the push.
    refs = {"HEAD": "", f"refs/heads/{base}": "", f"refs/heads/{branch}": ""}
    try:
        answer = _git(repo, "ls-remote", "--symref", push_urls[0], *refs)  # the address that gets the push
    except Refused as exc:
        raise Refused(f"origin did not answer, and the plan needs the server's own state. Try again when you are online. ({exc})") from None
    match = re.search(r"^ref: refs/heads/(\S+)\tHEAD$", answer, re.MULTILINE)
    if not match:
        raise Refused("origin names no default branch. Set one on the server")
    if match.group(1) != base:
        raise Refused(f"the default branch of origin is {match.group(1)!r}, not {base!r}")
    for line in answer.splitlines():
        value, _, name = line.partition("\t")
        if name in refs and not value.startswith("ref: "):
            refs[name] = value
    base_commit, on_remote = refs[f"refs/heads/{base}"], refs[f"refs/heads/{branch}"]
    if not base_commit:
        raise Refused(f"origin has no branch {base!r}")
    local = _run(["git", "rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{base}^{{commit}}"], repo, 60)
    if _text(local.stdout) != base_commit:
        raise Refused(f"the local origin/{base} is not the commit that origin has now. Run git fetch origin, check the branch, and try again")

    commit = _git(repo, "rev-parse", "--verify", "HEAD^{commit}").strip()
    commits = _git(repo, "rev-list", "--parents", f"{base_commit}..{commit}").splitlines()
    if not commits:
        raise Refused(f"{branch} has no commit that origin/{base} lacks")
    if any(len(line.split()) != 2 for line in commits):
        raise Refused(f"{branch} has a merge or a commit without a parent. Make it from origin/{base} with the post only")
    if on_remote and on_remote != commit:
        raise Refused(f"{branch} exists on origin with another commit")

    fork = _git(repo, "merge-base", base_commit, commit).strip()
    raw = _git(repo, "diff-tree", "-r", "--raw", "-z", "--no-renames", "--no-abbrev", fork, commit).split("\0")
    files, blobs = [], {}
    for info, name in zip(raw[::2], raw[1::2]):
        mode, status = info.split()[1], info.split()[4]
        if status != "A" or mode != "100644":
            hint = ". Remove its executable bit and commit again" if (status, mode) == ("A", "100755") else ""
            raise Refused(f"the branch may only add plain files, but it changes {name!r} (status {status}, mode {mode}){hint}")
        kind = kind_of(name, slug)
        if not kind:
            raise Refused(
                f"the branch may only add the post {slug!r} (.md or .mdx) and images named {slug}-hero or {slug}-2, but it adds {name!r}"
            )
        files.append((kind, name))
        blobs[name] = info.split()[3]
    posts = [name for kind, name in files if kind == "post"]
    if not posts:
        raise Refused(f"the branch does not add the post {slug!r} (.md or .mdx)")
    if len(posts) > 1:
        raise Refused(f"the branch adds {len(posts)} files that are the post {slug!r}, and only one is allowed: {', '.join(map(repr, posts))}")
    refuse_lfs(repo, branch, blobs)
    # Every commit goes out, so a file that a later commit removed again is public too.
    names = {name for _, name in files}
    for line in commits:
        step = _git(repo, "diff-tree", "-r", "--name-only", "-z", "--no-renames", *reversed(line.split())).split("\0")
        if hidden := sorted(set(filter(None, step)) - names):
            raise Refused(f"an earlier commit of the branch holds {hidden[0]!r}, which the last one does not add. Make one clean commit")
    return {
        "repo": repo, "branch": branch, "base": base, "commit": commit, "commits": len(commits), "files": files,
        "where": f"{host}/{path}" if host else path, "on_remote": bool(on_remote), "push_url": push_urls[0],
        "programs": own_programs(repo), "pre_push": has_pre_push_hook(repo),
    }


def read_body(body_file: str | None) -> bytes:
    if not body_file:
        raise Refused("--github needs --body-file")
    try:
        body = Path(body_file).read_bytes()
        text = body.decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise Refused(f"cannot read the PR body as UTF-8 text: {exc}") from None
    if not text.strip() or len(body) > MAX_BODY_BYTES:
        raise Refused(f"the PR body must have 1 to {MAX_BODY_BYTES} bytes")
    return body


def publish(state: dict, github: str | None, title: str, body: bytes | None) -> dict:
    """Push the approved commit and open the Pull Request."""
    repo, branch, commit = state["repo"], state["branch"], state["commit"]
    result = {"status": "pushed", "remote": state["where"], "branch": branch, "commit": commit, "pull_request": None}
    # The commit id, not the branch name: a commit made after the approval is not sent.
    _git(
        repo, "-c", "push.followTags=false", "push", "--no-follow-tags", "--recurse-submodules=no",
        state["push_url"], f"{commit}:refs/heads/{branch}", timeout=300,
    )
    if _git(repo, "ls-remote", state["push_url"], f"refs/heads/{branch}").split()[:1] != [commit]:
        raise Refused(f"the push ended, but {branch} on origin does not show the commit. Check the repository page")
    # The push went to an address, so git did not note it for origin. Both lines are only a convenience.
    _run(["git", "update-ref", f"refs/remotes/origin/{branch}", commit], repo, 30)
    _run(["git", "branch", f"--set-upstream-to=origin/{branch}", branch], repo, 30)
    if not github:
        return result

    try:
        proc = _run(
            ["gh", "pr", "create", "--repo", f"github.com/{github}", "--base", state["base"], "--head", branch,
             "--title", title, "--body-file", "-"],
            repo, 120, body,
        )
        error = _text(proc.stderr) if proc.returncode else None
    except Refused as exc:
        error = str(exc)
    if error is not None:
        result.update(
            status="pushed_without_pull_request",
            error=f"The branch is pushed, but the Pull Request is not confirmed: {error}",
            next="Look at the repository page first. Then open the Pull Request there, or run the script again for a new plan.",
        )
        return result
    result.update(status="published", pull_request=_text(proc.stdout).splitlines()[-1] if proc.stdout.strip() else None)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Push a blog branch and open its Pull Request, after approval")
    parser.add_argument("--repo", required=True, help="Top folder of the site repository")
    parser.add_argument("--slug", required=True, help="Slug of the post; the branch is seo/<slug>")
    parser.add_argument("--base", required=True, help="Default branch of origin")
    parser.add_argument("--github", metavar="OWNER/NAME", help="Open a Pull Request on this GitHub repository")
    parser.add_argument("--body-file", help="File with the text of the Pull Request")
    approval_gate.add_plan_argument(parser)
    args = parser.parse_args()

    title = f"feat(blog): add post {args.slug}"
    try:
        state = check_repository(args.repo, args.slug, args.base, args.github)
        body = None
        if args.github:
            body = read_body(args.body_file)
            if _run(["gh", "auth", "status", "--hostname", "github.com"], state["repo"], 60).returncode:
                raise Refused("gh is not signed in to github.com. Sign in, or leave out --github to push the branch only")
        elif args.body_file:
            raise Refused("--body-file needs --github")
    except Refused as exc:
        print(json.dumps({"status": "refused", "done": False, "message": f"Nothing was sent: {exc}"}, indent=2))
        return 1

    what = f"push the branch {state['branch']}" + (" and open a Pull Request" if args.github else "")
    approval_gate.gate_or_exit(
        args.plan,
        app="claude-seo",
        action=what,
        target=state["where"],
        items=len(state["files"]),
        max_cost_usd="0",
        details=[
            f"remote origin: {state['where']}",
            f"into: {state['base']}" if args.github else "opens no Pull Request",
            f"commit {state['commit']} ({state['commits']} new)" + (", already on origin" if state["on_remote"] else ""),
            *(f"adds {kind} {name!r}" for kind, name in state["files"]),
            *(f"this repository sets {setting}" for setting in state["programs"]),
            *(["your pre-push hook does not run"] if state["pre_push"] else []),
        ],
        params={"repo": str(state["repo"]), "branch": state["branch"], "base": state["base"],
                "github": args.github, "title": title},
        inputs={"commit": state["commit"], **({"pull request body": body} if body is not None else {})},
    )

    try:
        result = publish(state, args.github, title, body)
    except Refused as exc:
        print(json.dumps({"status": "error", "done": False, "message": f"The push is not confirmed: {exc}"}, indent=2))
        return 1
    print(json.dumps(result, indent=2))
    return 0 if result["status"] != "pushed_without_pull_request" else 1


if __name__ == "__main__":
    sys.exit(main())
