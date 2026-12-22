"""No command template may put page text into a shell argument.

A page title such as ``x"; rm -rf ~; "`` breaks out of ``--title "<title>"``.
Page text goes to a script in a file (``--pairs-file``, ``--file``), so a
template in skills/, agents/ or extensions/ must not have a placeholder that the
model would fill with text from a page.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

_COMMAND_RE = re.compile(
    r'claude-seo"? run \S+\.py|^\s*(?:\$ )?(?:sudo |env )?(?:python3?|node|npx|curl|gh|git|bash|sh|echo|printf)\s'
)
_PLACEHOLDER_RE = re.compile(r"<([A-Za-z][^<>\n]*)>|\{\{?\s*([A-Za-z][^{}\n]*?)\s*\}?\}")
_PAGE_TEXT_WORDS = frozenset(
    "title titles description descriptions desc headline headlines heading h1 text snippet excerpt quote "
    "anchor sentence paragraph passage body content copy caption alt claim review comment".split()
)
_FILE_WORDS = frozenset("file files path paths json html csv md txt dir folder url id type".split())
_TEXT_OPTION_RE = re.compile(
    r"--(?:title|description|desc|headline|heading|text|body|content|snippet|caption|anchor)"
    r"(?:=|\s+)(?:[\"'](?:\.\.\.|…|[^\"']*[<{])|\.\.\.|…|TEXT\b)"
)


def _commands(text: str) -> list[tuple[int, str]]:
    """(line number, command) for fenced code lines and inline code spans that run something."""
    found: list[tuple[int, str]] = []
    fenced = False
    for number, line in enumerate(text.splitlines(), 1):
        if re.match(r"^\s*(?:>\s*)?(?:```|~~~)", line):
            fenced = not fenced
            continue
        # An inline option after a command ("... or `--text "..."`") belongs to that command.
        if fenced or _COMMAND_RE.search(line):
            candidates = [line] if _COMMAND_RE.search(line) else []
        else:
            candidates = [span for span in re.findall(r"`([^`]+)`", line) if _COMMAND_RE.search(span)]
        found.extend((number, command) for command in candidates)
    return found


def _is_page_text(placeholder: str) -> bool:
    words = [w for w in re.split(r"[^a-z0-9]+", placeholder.lower()) if w]
    return bool(words) and words[-1] not in _FILE_WORDS and bool(_PAGE_TEXT_WORDS & set(words))


def _shell_part(command: str) -> str:
    """The code of a line: a prose line with inline code keeps only its code spans."""
    spans = re.findall(r"`([^`]+)`", command)
    return " ".join(spans) if spans else command


def _violations(text: str) -> list[tuple[int, str]]:
    hits = []
    for number, command in _commands(text):
        code = _shell_part(command)
        names = [a or b for a, b in _PLACEHOLDER_RE.findall(code)]
        if any(_is_page_text(n) for n in names) or _TEXT_OPTION_RE.search(code):
            hits.append((number, code.strip()))
    return hits


def _files() -> list[Path]:
    return sorted(p for top in ("skills", "agents", "extensions") for p in (ROOT / top).rglob("*.md"))


def test_templates_are_found() -> None:
    assert sum(len(_commands(p.read_text(encoding="utf-8"))) for p in _files()) > 150


def test_no_template_puts_page_text_in_a_shell_argument() -> None:
    problems = [
        f"{path.relative_to(ROOT)}:{number}: {code[:160]}"
        for path in _files()
        for number, code in _violations(path.read_text(encoding="utf-8"))
    ]
    assert not problems, "pass page text in a file instead:\n" + "\n".join(problems)


RUN = '"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run '


@pytest.mark.parametrize(
    "text",
    [
        f'```\n{RUN}metadata_template.py --title "<title>" --description "<desc>" --json\n```',
        f"Run `{RUN}metadata_template.py --title '<page title>'` now.",
        f"Run `{RUN}x.py <h1>` now.",
        f'**Script:** `{RUN}nlp_analyze.py --url <url> --json` or `--text "..."`',
        "```bash\necho \"{title}\" | wc -c\n```",
        "```bash\ngh issue create --title '<Page Title>'\n```",
    ],
)
def test_the_check_finds_page_text(text: str) -> None:
    assert _violations(text)


@pytest.mark.parametrize(
    "text",
    [
        f"`{RUN}metadata_template.py --pairs-file <metadata.json> --json`",
        f"`{RUN}content_quality.py <extracted-text-file> --json`",
        f'`{RUN}keyword_planner.py ideas "<seed>" --json`',
        f"`{RUN}render_page.py <url> --max-text 2000`",
        "```\n# <title> of the page\n<title>Example</title>\n```",
        "Write a `<title>` of 30 to 60 characters.",
    ],
)
def test_the_check_accepts_files_urls_and_plain_html(text: str) -> None:
    assert not _violations(text)
