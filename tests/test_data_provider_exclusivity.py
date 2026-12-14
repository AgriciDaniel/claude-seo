"""
Guards that keep removed third-party SEO data integrations from coming back.

DataForSEO is the only paid SEO data provider integrated in Claude SEO. The
Ahrefs, SE Ranking and Profound extensions, the Moz and Keywords
Everywhere clients and the Geoapify places queries were removed. These
tests fail if a new extension folder appears without being added here on
purpose, or if code, agents, hooks, installers or manifests start naming a
removed or listed vendor again.

Neutral citations of published studies in skill reference files are allowed
and are not scanned here.
"""
import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent

EXPECTED_EXTENSIONS = {
    "banana",
    "bing-webmaster",
    "dataforseo",
    "firecrawl",
    "matomo",
    "posthog",
    "shopify",
    "unlighthouse",
}

VENDOR_RE = re.compile(
    r"\b("
    r"serpapi|bright ?data|oxylabs|zenserp|serpstack|traject|valueserp|scaleserp|"
    r"ahrefs|similar ?web|semrush|se ?ranking|profound|moz|"
    r"keywords ?everywhere|keywordseverywhere|kwrds|majestic|sistrix|"
    r"seo ?review ?tools|seoreviewtools|geoapify"
    r")\b",
    re.IGNORECASE,
)

# Paths scanned: everything that runs, installs or instructs an agent.
SCANNED_DIRS = ("scripts", "extensions", "agents", "hooks", ".claude-plugin", ".codex-plugin", ".agents")
SCANNED_FILES = ("install.sh", "install.ps1", "uninstall.sh", "uninstall.ps1")
SCANNED_SUFFIXES = {".py", ".sh", ".ps1", ".js", ".json", ".md", ".toml", ".yml", ".yaml"}

# Known neutral hits: (relative path, exact line content after strip).
ALLOWED_LINES = {
    # Unmeasured-data disclaimer markers: a label saying the data did NOT
    # come from these tools.
    ("scripts/validate_audit_data.py", '"no ahrefs",'),
    ("scripts/validate_audit_data.py", '"no semrush",'),
}

# The installers list the skill names that releases up to v2.7.1 installed, so
# an old manual install can be cleaned. Only these removed names may appear,
# and only on the LEGACY_SKILLS line of these two files.
LEGACY_SKILL_FILES = ("install.sh", "uninstall.sh")
LEGACY_SKILL_NAMES = ("seo-ahrefs", "seo-profound", "seo-seranking")


def _allowed(rel: str, stripped: str) -> bool:
    if (rel, stripped) in ALLOWED_LINES:
        return True
    if rel in LEGACY_SKILL_FILES and stripped.startswith('LEGACY_SKILLS="'):
        rest = stripped
        for name in LEGACY_SKILL_NAMES:
            rest = rest.replace(f" {name} ", " ")
        return not VENDOR_RE.search(rest)
    return False


REMOVED_COMMANDS_RE = re.compile(r"/seo (ahrefs|seranking|profound|moz)\b", re.IGNORECASE)


def _scanned_paths():
    for name in SCANNED_FILES:
        path = REPO_ROOT / name
        if path.is_file():
            yield path
    for directory in SCANNED_DIRS:
        root = REPO_ROOT / directory
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*")):
            if path.is_file() and path.suffix in SCANNED_SUFFIXES and "__pycache__" not in path.parts:
                yield path


def test_extension_folders_are_the_expected_set():
    found = {p.name for p in (REPO_ROOT / "extensions").iterdir() if p.is_dir()}
    assert found == EXPECTED_EXTENSIONS, (
        "extensions/ changed. A new data provider must not be added without "
        f"an owner decision. Unexpected: {sorted(found - EXPECTED_EXTENSIONS)}, "
        f"missing: {sorted(EXPECTED_EXTENSIONS - found)}"
    )


def test_no_removed_or_listed_vendor_in_code_agents_or_installers():
    hits = []
    for path in _scanned_paths():
        rel = path.relative_to(REPO_ROOT).as_posix()
        text = path.read_text(encoding="utf-8", errors="replace")
        for lineno, line in enumerate(text.splitlines(), 1):
            if VENDOR_RE.search(line) and not _allowed(rel, line.strip()):
                hits.append(f"{rel}:{lineno}: {line.strip()[:120]}")
    assert not hits, "Vendor names found where integrations would live:\n" + "\n".join(hits)


@pytest.mark.parametrize(
    "rel", ["README.md", "skills/seo/SKILL.md", "docs/COMMANDS.md", "AGENTS.md", "CLAUDE.md"]
)
def test_removed_commands_are_not_advertised(rel):
    path = REPO_ROOT / rel
    if not path.is_file():
        pytest.skip(f"{rel} not present")
    matches = REMOVED_COMMANDS_RE.findall(path.read_text(encoding="utf-8"))
    assert not matches, f"{rel} still advertises removed commands: {sorted(set(matches))}"


# Repositories the owner approved for docs/COMMUNITY-INTEGRATIONS.md. Add a URL
# only after checking it connects no paid SEO data provider other than
# DataForSEO and no paid scraping service.
APPROVED_COMMUNITY_LISTINGS: set[str] = set()
REMOVED_LISTING_RE = re.compile(r"\b(proxlane|cloro|goanyapi|specstream|apify)\b", re.IGNORECASE)


def test_community_page_lists_no_paid_data_provider():
    text = (REPO_ROOT / "docs" / "COMMUNITY-INTEGRATIONS.md").read_text(encoding="utf-8")
    assert "## Listed" in text and "## Getting listed" in text, "page headings changed"
    listed = text.split("## Listed", 1)[1].split("## Getting listed", 1)[0]
    links = {
        u.rstrip(".,")
        for u in re.findall(r"(?:https?://|www\.|github\.com/)[^\s)>\]]+", listed)
    }
    unapproved = sorted(links - APPROVED_COMMUNITY_LISTINGS)
    assert not unapproved, (
        "DataForSEO is the only paid SEO data provider Claude SEO integrates or lists. "
        "Approve these listings in APPROVED_COMMUNITY_LISTINGS or remove them:\n"
        + "\n".join(unapproved)
    )
    vendors = sorted(
        {m.group(0) for m in VENDOR_RE.finditer(text)}
        | {m.group(0) for m in REMOVED_LISTING_RE.finditer(text)}
    )
    assert not vendors, f"community page names a removed or listed vendor: {vendors}"


# Skill and reference docs may cite published studies from SEO vendors, so the
# full vendor list cannot be applied there. Two narrower checks still hold:
# providers that are never cited as a study source must not appear at all, and
# no vendor may appear next to integration wording (API, MCP, key, extension).
DOC_DIRS = ("skills", "docs")
DOC_FILES = ("README.md",)
NEVER_CITED_RE = re.compile(
    r"\b("
    r"serpapi|bright ?data|oxylabs|zenserp|serpstack|traject|valueserp|scaleserp|"
    r"keywords ?everywhere|keywordseverywhere|kwrds|majestic|sistrix|"
    r"seo ?review ?tools|seoreviewtools|geoapify"
    r")\b",
    re.IGNORECASE,
)
_CITED = r"(?:ahrefs|semrush|moz|similar ?web|profound|se ?ranking)"
_WIRING = r"(?:api|mcp|key|token|extension|credentials?)"
INTEGRATION_WORDING_RE = re.compile(
    rf"\b{_CITED}\b[\w ]{{0,12}}\b{_WIRING}\b|\b(?:api|mcp)\.{_CITED}\b",
    re.IGNORECASE,
)


# A list of sites to leave out of competitor research, not an integration.
DOC_ALLOWED_FILES = {"skills/seo-content-brief/references/excluded-domains.md"}


def _doc_paths():
    for name in DOC_FILES:
        path = REPO_ROOT / name
        if path.is_file():
            yield path
    for directory in DOC_DIRS:
        root = REPO_ROOT / directory
        if root.is_dir():
            yield from sorted(p for p in root.rglob("*.md") if p.is_file())


def test_docs_and_skills_do_not_wire_up_another_data_provider():
    hits = []
    for path in _doc_paths():
        rel = path.relative_to(REPO_ROOT).as_posix()
        if rel in DOC_ALLOWED_FILES:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for lineno, line in enumerate(text.splitlines(), 1):
            if NEVER_CITED_RE.search(line) or INTEGRATION_WORDING_RE.search(line):
                hits.append(f"{rel}:{lineno}: {line.strip()[:120]}")
    assert not hits, (
        "Skill or doc text names a data provider that is not integrated, or "
        "describes wiring one up. Study citations are fine; integrations are not:\n"
        + "\n".join(hits)
    )
