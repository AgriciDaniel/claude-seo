"""The FLOW prompts are plugin files, each different, and all named by the skill."""

import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FLOW = ROOT / "skills" / "seo-flow"
PROMPTS = FLOW / "references" / "prompts"


def _files():
    return sorted(p for p in PROMPTS.rglob("*.md") if p.name != "README.md")


def test_index_lists_exactly_the_shipped_prompts():
    listed = set(re.findall(r"`((?:win/)?[a-z0-9-]+\.md)`", (PROMPTS / "README.md").read_text(encoding="utf-8")))
    assert listed == {p.relative_to(PROMPTS).as_posix() for p in _files()}


def test_no_two_prompts_share_the_same_prompt_text():
    """38 of 41 prompts once differed only in title and stage word."""
    seen = {}
    for path in _files():
        block = re.search(r"```text\n(.*?)```", path.read_text(encoding="utf-8"), re.S)
        assert block, path
        text = re.sub(r"(?i)\b(find|leverage|optimize|win|local)\b", "STAGE", block.group(1))
        digest = hashlib.sha256(" ".join(text.split()).encode()).hexdigest()
        assert digest not in seen, f"{path.name} repeats {seen.get(digest)}"
        seen[digest] = path.name


def test_skill_and_agent_only_name_prompt_files_that_exist():
    for doc in (FLOW / "SKILL.md", ROOT / "agents" / "seo-flow.md"):
        text = doc.read_text(encoding="utf-8")
        for name in re.findall(r"references/([A-Za-z0-9_/-]+\.md)", text):
            assert (FLOW / "references" / name).is_file(), f"{doc.name}: {name}"
