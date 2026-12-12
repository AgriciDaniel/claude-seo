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
- ``/seo publish`` is routed like every other sub-skill.
"""

from __future__ import annotations

import re
from pathlib import Path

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
    lines.extend(re.findall(r"`((?:git|gh|cp) [^`]+)`", text))
    return lines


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
    assert any(re.search(r"git\b.*\bfetch origin '<default>'", c) for c in commands)
    assert any(
        re.search(r"git\b.*\bswitch\b.*-c 'seo/<slug>' 'origin/<default>'", c)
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
