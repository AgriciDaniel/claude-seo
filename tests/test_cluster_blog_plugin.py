"""`/seo cluster execute` finds the blog plugin under its current and its new name."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

SKILL = (Path(__file__).resolve().parents[1] / "skills" / "seo-cluster" / "SKILL.md").read_text(encoding="utf-8")
CHECK = SKILL.split("### Check for claude-blog", 1)[1].split("**If claude-blog", 1)[0]


@pytest.mark.parametrize("installed", [
    ".claude/skills/blog/SKILL.md",
    ".claude/plugins/cache/any-market/claude-blog/2.0.0/skills/blog/SKILL.md",
    ".claude/plugins/cache/any-market/blog-engine/3.0.0/skills/blog/SKILL.md",
])
def test_every_install_layout_is_found(tmp_path: Path, installed: str) -> None:
    patterns = re.findall(r"~/(\S+SKILL\.md)", CHECK)
    target = tmp_path / installed
    target.parent.mkdir(parents=True)
    target.write_text("---\nname: blog\n---\n", encoding="utf-8")
    assert [p for pattern in patterns for p in tmp_path.glob(pattern)] == [target]


def test_both_plugin_names_are_accepted_for_the_skill() -> None:
    assert "claude-blog:blog-write" in CHECK and "blog-engine:blog-write" in CHECK


def test_delivered_posts_are_left_to_the_blog_plugin() -> None:
    workflow = Path(__file__).resolve().parents[1] / "skills/seo-cluster/references/execution-workflow.md"
    for text in (SKILL, workflow.read_text(encoding="utf-8")):
        assert "planned-links.txt" in text and "cluster-link-patches.md" in text
        assert "inject the new post" not in text and "cluster-link:cluster" not in text
