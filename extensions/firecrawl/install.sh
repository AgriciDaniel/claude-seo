#!/usr/bin/env bash
set -euo pipefail

# Firecrawl Extension Installer for Claude SEO
# Wraps everything in main() to prevent partial execution on network failure

main() {
    SKILL_DIR="${HOME}/.claude/skills/seo-firecrawl"
    # MCP servers live in ~/.claude.json (the file `claude mcp add` writes).
    # NOT ~/.claude/settings.json - `mcpServers` is not a key Claude Code reads
    # there, so entries written to settings.json silently never load.
    MCP_CONFIG_FILE="${HOME}/.claude.json"

    echo "════════════════════════════════════════"
    echo "║   Firecrawl Extension - Installer    ║"
    echo "║   For Claude SEO                     ║"
    echo "════════════════════════════════════════"
    echo ""

    # Determine script directory (works from repo or standalone path)
    SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

    # Check if running from repo or standalone
    if [ -f "${SCRIPT_DIR}/skills/seo-firecrawl/SKILL.md" ]; then
        SOURCE_DIR="${SCRIPT_DIR}"
    elif [ -f "${SCRIPT_DIR}/extensions/firecrawl/skills/seo-firecrawl/SKILL.md" ]; then
        SOURCE_DIR="${SCRIPT_DIR}/extensions/firecrawl"
    else
        echo "x Cannot find extension source files."
        echo "  Run this script from the claude-seo repo: ./extensions/firecrawl/install.sh"
        exit 1
    fi
    # shellcheck source=extensions/common.sh
    . "${SOURCE_DIR}/../common.sh"

    # Check prerequisites
    ext_find_claude_seo "${SOURCE_DIR}"
    if [ -z "${INSTALL_MODE}" ]; then
        echo "x Claude SEO is not installed."
        echo "  Install it first:"
        echo "    git clone --depth 1 --branch v4.0.0 https://github.com/AgriciDaniel/claude-seo.git"
        echo "    bash claude-seo/install.sh"
        exit 1
    fi
    echo "v Claude SEO detected"

    if ! command -v node >/dev/null 2>&1; then
        echo "x Node.js is required but not installed."
        echo "  Install Node.js 22+: https://nodejs.org/"
        exit 1
    fi

    NODE_VERSION=$(node -v | sed 's/v//' | cut -d. -f1)
    if [ "${NODE_VERSION}" -lt 22 ]; then
        echo "x Node.js 22+ required (found v${NODE_VERSION})."
        echo "  Update: https://nodejs.org/"
        exit 1
    fi
    echo "v Node.js v$(node -v | sed 's/v//') detected"

    if ! command -v npx >/dev/null 2>&1; then
        echo "x npx is required but not found (comes with npm)."
        exit 1
    fi
    echo "v npx detected"

    # Prompt for credentials
    echo ""
    echo "Firecrawl API key required."
    echo "Sign up at: https://www.firecrawl.dev/app/sign-up"
    echo "Plans, free credits and costs: https://docs.firecrawl.dev/billing"
    echo ""

    read -rsp "Firecrawl API key: " FIRECRAWL_API_KEY
    echo ""
    if [ -z "${FIRECRAWL_API_KEY}" ]; then
        echo "x API key cannot be empty."
        exit 1
    fi

    echo ""
    # Merge MCP config into ~/.claude.json
    echo "-> Configuring MCP server..."

    # Credentials travel in the environment (never argv, never interpolated into the source string)
    # and the settings file is written atomically with 0600 permissions.
    CLAUDE_SEO_SECRET="${FIRECRAWL_API_KEY}" python3 -I - "${MCP_CONFIG_FILE}" <<'PY'
import json, os, sys, tempfile

# A linked ~/.claude.json (dotfiles) stays a link: write to its target.
settings_path, api_key = os.path.realpath(sys.argv[1]), os.environ["CLAUDE_SEO_SECRET"]
NAME = 'firecrawl-mcp'
PACKAGE = 'firecrawl-mcp'
ENV_NAMES = {'FIRECRAWL_API_KEY'}

if os.path.exists(settings_path):
    try:
        with open(settings_path, encoding='utf-8') as f:
            settings = json.load(f)
    except ValueError:
        sys.exit(f"✗ {settings_path} is not valid JSON. Nothing was changed; fix it and rerun.")
else:
    settings = {}


def written_by_installer(entry):
    if not isinstance(entry, dict) or set(entry) != {'command', 'args', 'env'}:
        return False
    args, env = entry['args'], entry['env']
    return (
        entry['command'] == 'npx'
        and isinstance(args, list) and len(args) == 2 and args[0] == '-y'
        and str(args[1]).split('@')[0] == PACKAGE
        and isinstance(env, dict) and 'FIRECRAWL_API_KEY' in env and set(env) <= ENV_NAMES
    )


if not isinstance(settings, dict) or not isinstance(settings.get('mcpServers') or {}, dict):
    sys.exit(f"✗ {settings_path} does not have the expected structure. Nothing was changed; fix it and rerun.")
servers = settings.get('mcpServers') or {}
settings['mcpServers'] = servers
if NAME in servers and not written_by_installer(servers[NAME]):
    print(f"  ! ~/.claude.json already has a {NAME} server that this installer did not write. It was kept,")
    print("    and the credentials you entered were not saved. To replace it, run:")
    print(f"    claude mcp remove {NAME}")
    print("    and then run this installer again.")
    sys.exit(0)

# The pin stays at 3.11.0: the current release asks for a newer Node.js, and
# our commands were not tested with it (checked 2026-12-22).
servers['firecrawl-mcp'] = {
    'command': 'npx',
    'args': ['-y', 'firecrawl-mcp@3.11.0'],
    'env': {
        'FIRECRAWL_API_KEY': api_key,
    },
}

os.makedirs(os.path.dirname(settings_path) or '.', exist_ok=True)
fd, tmp = tempfile.mkstemp(dir=os.path.dirname(settings_path) or '.', prefix='.settings.', suffix='.json')
try:
    with os.fdopen(fd, 'w') as f:
        json.dump(settings, f, indent=2)
    os.chmod(tmp, 0o600)
    os.replace(tmp, settings_path)
except BaseException:
    try:
        os.unlink(tmp)
    except OSError:
        pass
    raise

print('  v MCP server configured in ~/.claude.json')
PY

    # Install skill
    echo "-> Installing Firecrawl skill..."
    # The plugin does not ship this skill, so it is copied on every install.
    ext_claim "skills/seo-firecrawl" "seo-firecrawl"
    mkdir -p "${SKILL_DIR}"
    cp "${SOURCE_DIR}/skills/seo-firecrawl/SKILL.md" "${SKILL_DIR}/SKILL.md"
    ext_record "seo-firecrawl" "skills/seo-firecrawl"

    # Pre-warm npm package without starting the MCP server binary.
    echo "-> Pre-downloading firecrawl-mcp..."
    npx --yes --package=firecrawl-mcp@3.11.0 -- node -e "" >/dev/null 2>&1 || true

    echo ""
    echo "v Firecrawl extension installed successfully!"
    echo ""
    echo "Usage:"
    echo "  1. Start Claude Code:  claude"
    echo "  2. Run commands:"
    echo "     /seo firecrawl crawl https://example.com"
    echo "     /seo firecrawl map https://example.com"
    echo "     /seo firecrawl scrape https://example.com/page"
    echo "     /seo firecrawl search \"site:example.com your query\""
    echo ""
    echo "Documentation: extensions/firecrawl/README.md"
    echo "To uninstall: ./extensions/firecrawl/uninstall.sh"
}

main "$@"
