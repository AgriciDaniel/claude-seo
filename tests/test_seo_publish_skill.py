"""Contract for skills/seo-publish (PR #576).

seo-publish turns an existing article file into a Git branch and Pull Request in
the user's site repository. It runs shell commands in the user's repo and can
write to their remote, so these tests pin the safety and scope properties the
review asked for:

- article text never reaches a shell string (commit message and PR body go
  through files, no ``git commit -m``);
- every file the skill writes is staged, including the hero image;
- the branch is cut from the fetched default branch, not from current HEAD;
- a dirty working tree is refused;
- push, ``gh pr create`` and CMS publishing wait for the user's yes;
- writing and rewriting are left to Claude Blog, and no third-party connector
  is named or promoted;
- ``/seo publish`` is routed like every other sub-skill;
- the default branch name, which whoever controls ``origin`` chooses, is
  checked against a safe pattern before any command uses it, and ``--`` comes
  before every ref and path argument (review finding: quote break-out and
  ``--upload-pack`` injection through ``git fetch``);
- only image files whose real path is inside the article's folder or the site
  repository are copied (review finding: ``../../.config/...`` copied a
  credential file into the commit);
- the collision check and the sampling of existing posts read
  ``origin/<default>``, not the working tree, and images get unique names.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "seo-publish" / "SKILL.md"


def _text() -> str:
    return SKILL.read_text(encoding="utf-8")


def _fenced_commands() -> list[str]:
    """Lines inside fenced bash blocks plus inline-code commands."""
    text = _text()
    lines: list[str] = []
    for block in re.findall(r"```bash\n(.*?)```", text, re.DOTALL):
        lines.extend(line.strip() for line in block.splitlines() if line.strip())
    lines.extend(re.findall(r"`((?:git|gh|cp|mkdir|realpath) [^`]+)`", text))
    return lines


def _section(heading: str, end: str) -> str:
    text = _text()
    start = text.index(heading)
    return text[start : text.index(end, start)]


def _default_branch_pattern() -> re.Pattern[str]:
    section = _section("Check the default branch name", "**Fetch it:**")
    match = re.search(r"full match of\s+`\^([^`]+)\$`", section)
    assert match, "default-branch pattern missing from Step 0"
    return re.compile(match.group(1))


def _path_pattern() -> re.Pattern[str]:
    section = _section("**Path rule:**", "\n- Wrap")
    match = re.search(r"full match of\s+`\^([^`]+)\$`", section)
    assert match, "path rule pattern missing"
    return re.compile(match.group(1))


def _image_extensions() -> set[str]:
    section = _section("image extensions", "Resolve it")
    return set(re.findall(r"`(\.[a-z0-9]+)`", section))


def _default_branch_ok(name: str) -> bool:
    return (
        bool(_default_branch_pattern().fullmatch(name))
        and ".." not in name
        and len(name) <= 100
    )


# The two default-branch names the review used against `git fetch origin
# '<default>'` (both accepted by Git as branch names).
QUOTE_BREAKOUT = "x';touch${IFS}/tmp/PWN;'"
OPTION_INJECTION = "--upload-pack=touch${IFS}/tmp/PWN;git-upload-pack"


def test_skill_exists_with_frontmatter_name():
    assert SKILL.is_file()
    assert re.search(r"^name: seo-publish$", _text(), re.MULTILINE)


def test_commit_message_comes_from_a_file_not_the_command_line():
    commands = _fenced_commands()
    assert not any(re.search(r"git\b.*\bcommit\b.*\s-m\b", c) for c in commands)
    assert any(re.search(r"git\b.*\bcommit -F ", c) for c in commands)


def test_no_article_placeholders_inside_shell_commands():
    for command in _fenced_commands():
        assert not re.search(r"<(article-)?title>|<description>|<tags>", command), command


def test_pr_body_uses_a_file_and_title_is_built_from_slug():
    text = _text()
    assert "--body-file" in text
    gh_lines = [c for c in _fenced_commands() if "--title" in c]
    assert gh_lines, "gh pr create example missing"
    for line in gh_lines:
        title = re.search(r"--title '([^']*)'", line)
        assert title and "<slug>" in title.group(1)
        assert "title>" not in title.group(1)


def test_every_written_file_is_staged_including_the_image():
    add_lines = [c for c in _fenced_commands() if re.search(r"\bgit\b.*\badd\b", c)]
    assert add_lines
    assert any("-hero." in line for line in add_lines)


def test_branch_is_cut_from_fetched_default_branch():
    commands = _fenced_commands()
    assert any(re.search(r"git\b.*\bfetch origin -- '<default>'", c) for c in commands)
    assert any(
        re.search(r"git\b.*\bswitch\b.*-c 'seo/<slug>' -- 'origin/<default>'", c)
        for c in commands
    )
    assert not any(re.search(r"git\b.*checkout -b", c) for c in commands)


def test_dirty_working_tree_is_refused():
    text = _text()
    assert "status --porcelain" in text
    assert re.search(r"Refuse a dirty tree", text)


def test_remote_writes_wait_for_the_user():
    text = _text()
    assert re.search(r"Ask Before Any Remote Write", text)
    assert re.search(r"Wait for an explicit yes", text)
    assert re.search(r"Only after the yes", text)
    ask = text.index("Ask Before Any Remote Write")
    push = text.index("push -u origin")
    pr = text.index("gh pr create --base")
    assert ask < push < pr
    assert "--no-verify" not in re.sub(r"Do not pass `--no-verify`", "", text)


def test_scope_points_writing_to_claude_blog_and_names_no_vendor():
    text = _text()
    assert "/blog write" in text and "/blog rewrite" in text
    assert "from `seo-content`" not in text
    assert "The SEO Agent" not in text
    assert "publish_article" not in text


def test_publish_is_routed_like_other_sub_skills():
    orchestrator = (ROOT / "skills" / "seo" / "SKILL.md").read_text(encoding="utf-8")
    commands = (ROOT / "docs" / "COMMANDS.md").read_text(encoding="utf-8")
    claude = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    for text in (orchestrator, commands, claude, agents):
        assert "`/seo publish" in text
    assert "**seo-publish**" in orchestrator
    assert "seo-publish/" in claude and "seo-publish/" in agents


def test_orchestrator_counts_match_skill_directories():
    skill_dirs = [p for p in (ROOT / "skills").iterdir() if (p / "SKILL.md").is_file()]
    orchestrator = (ROOT / "skills" / "seo" / "SKILL.md").read_text(encoding="utf-8")
    sub_skills = len(skill_dirs) - 1  # `seo` itself is the orchestrator
    assert f"Orchestrates {sub_skills} sub-skills" in orchestrator
    assert f"This skill orchestrates {sub_skills} specialized sub-skills" in orchestrator
    numbered = re.findall(r"^\d+\. \*\*(seo-[a-z0-9-]+)\*\*", orchestrator, re.MULTILINE)
    assert len(numbered) == sub_skills
    assert sorted(numbered) == sorted(p.name for p in skill_dirs if p.name != "seo")


def test_default_branch_name_is_checked_before_any_command_uses_it():
    text = _text()
    for bad in (QUOTE_BREAKOUT, OPTION_INJECTION, "-x", "a..b", "a b", "x$(id)", "x`id`"):
        assert not _default_branch_ok(bad), bad
    for good in ("main", "master", "trunk", "develop", "release/2026.1", "gh-pages", "v2_x"):
        assert _default_branch_ok(good), good
    assert "contains no `..`" in text
    assert re.search(r"If it fails, do not run any command with it", text)
    check = text.index("Check the default branch name")
    first_use = min(
        text.index(needle)
        for needle in ("'<default>'", "'origin/<default>'", "'origin/<default>:")
    )
    assert check < first_use


def test_old_fetch_template_without_double_dash_is_gone():
    text = _text()
    assert "fetch origin '<default>'" not in text
    assert "git -C '<repo>' fetch origin -- '<default>'" in text


_OPTION_VALUE = re.compile(r"(?:-C|-F|-c|--base|--head|--title|--body-file) '[^']*'")


def test_double_dash_comes_before_every_ref_and_path_argument():
    """Quoted positional values sit after ``--`` unless they are revisions with
    a fixed ``origin/`` or ``refs/heads/`` prefix (which cannot start with -)."""
    checked = 0
    for line in _fenced_commands():
        for command in line.split("&&"):
            command = re.sub(r"#.*$", "", command)
            command = _OPTION_VALUE.sub("", command)
            head, sep, _tail = command.partition(" -- ")
            for value in re.findall(r"'([^']*)'", head):
                assert value.startswith(("origin/", "refs/heads/")), (line, value)
            checked += 1
    assert checked >= 15


def test_image_copy_is_limited_to_checked_image_files():
    text = _text()
    exts = _image_extensions()
    assert exts == {".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".svg"}
    # The review's credential case is refused by the extension list alone.
    attack = "../../.config/claude-seo/oauth-token.json"
    assert not attack.lower().endswith(tuple(exts))
    assert ".." in attack.split("/")
    assert re.search(r"contains a `\.\.` component", text)
    assert _path_pattern().fullmatch("hero image.png")
    assert not _path_pattern().fullmatch("x';id;'.png")
    # Resolved real path must stay inside the article folder or the repo.
    assert "realpath -- '<article-dir>/<reference>'" in text
    assert "`<article-dir>/` or `<repo-real>/`" in text
    assert "symlink" in text
    assert re.search(r"real path's own extension", text)
    # Copy only from the checked real path, never from the raw reference.
    cp_lines = [c for c in _fenced_commands() if c.startswith("cp ")]
    assert cp_lines
    for line in cp_lines:
        assert line.startswith("cp -- '<real-path>' "), line
    assert "<source-image>" not in text


def test_images_get_unique_names_and_folder_is_created():
    text = _text()
    assert "`<slug>-hero.<ext>`" in text
    assert "`<slug>-2.<ext>`" in text
    assert "mkdir -p -- '<repo>/<image-dir>'" in text


def test_collision_check_and_sampling_read_the_fetched_default_branch():
    text = _text()
    assert (
        "git -C '<repo>' ls-tree -r --name-only 'origin/<default>' -- '<target-path>'"
        in text
    )
    assert "git -C '<repo>' show 'origin/<default>:<path>' --" in text
    assert "ls-remote --heads origin -- 'refs/heads/seo/<slug>'" in text
    # Belt and braces after the switch: nothing may be overwritten.
    assert "ls-files -- '<content-dir>/<filename>'" in text
    assert re.search(r"every line must start with `A `", text)
    assert re.search(r"full match \(Python `re\.fullmatch`", text)


def test_message_and_pr_body_files_use_absolute_git_paths():
    text = _text()
    assert "rev-parse --path-format=absolute --git-path SEO_PUBLISH_MSG" in text
    assert "rev-parse --path-format=absolute --git-path SEO_PUBLISH_PR_BODY.md" in text
    assert "rev-parse --git-path SEO_PUBLISH_MSG`" not in text


def test_user_is_told_which_branch_they_are_left_on():
    assert "git -C '<repo>' switch -`" in _text()


def test_docs_explain_tilde_and_windows_paths():
    commands = (ROOT / "docs" / "COMMANDS.md").read_text(encoding="utf-8")
    section = commands[commands.index("### `/seo publish") :]
    section = section[: section.index("\n---")]
    assert "C:/Users/" in section  # Windows example with forward slashes
    assert re.search(r"expands a leading `~`", section)
    assert "forward slashes" in section and "Git Bash" in section
    skill = _text()
    assert "Replace a leading `~` with the home directory yourself" in skill
    assert "Git Bash" in skill and "C:/Users/me/blog" in skill


def _fetch_template() -> str:
    for command in _fenced_commands():
        if " fetch origin " in command:
            return command
    raise AssertionError("fetch command missing")


@pytest.mark.skipif(
    os.name == "nt" or not shutil.which("git") or not shutil.which("bash"),
    reason="needs POSIX bash and git",
)
def test_fetch_template_does_not_run_an_injected_upload_pack(tmp_path):
    """Run the skill's own fetch command with the review's option-injection
    branch name. Even if the name check were skipped, ``--`` keeps Git from
    reading it as ``--upload-pack``; the name check refuses it first."""
    marker = tmp_path / "PWN"
    evil = f"--upload-pack=touch${{IFS}}{marker};git-upload-pack"
    env = {
        **os.environ,
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.invalid",
    }

    def git(*args: str, cwd: Path = tmp_path) -> str:
        return subprocess.run(
            ["git", *args], cwd=cwd, env=env, check=True, capture_output=True, text=True
        ).stdout.strip()

    remote = tmp_path / "remote"
    git("init", "-q", str(remote))
    git("commit", "-q", "--allow-empty", "-m", "init", cwd=remote)
    git("update-ref", f"refs/heads/{evil}", "HEAD", cwd=remote)
    git("symbolic-ref", "HEAD", f"refs/heads/{evil}", cwd=remote)
    clone = tmp_path / "clone"
    git("clone", "-q", str(remote), str(clone))
    default = git("symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD", cwd=clone)
    default = default.removeprefix("origin/")
    assert default == evil
    assert not _default_branch_ok(default)

    command = _fetch_template().replace("<repo>", str(clone)).replace("<default>", default)
    subprocess.run(["bash", "-c", command], env=env, capture_output=True, text=True)
    assert not marker.exists(), command
    # The pre-fix template ran the injected command in the review.
    old = command.replace(" fetch origin -- ", " fetch origin ")
    subprocess.run(["bash", "-c", old], env=env, capture_output=True, text=True)
    assert marker.exists(), "control: the template without -- should be injectable"
