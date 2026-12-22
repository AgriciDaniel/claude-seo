#!/usr/bin/env bash
set -euo pipefail

# DataForSEO Extension Installer for Claude SEO
# Wraps everything in main() to prevent partial execution on network failure

main() {
    SKILL_DIR="${HOME}/.claude/skills/seo-dataforseo"
    AGENT_DIR="${HOME}/.claude/agents"
    # MCP servers live in ~/.claude.json (the file `claude mcp add` writes).
    # NOT ~/.claude/settings.json - `mcpServers` is not a key Claude Code reads
    # there, so entries written to settings.json silently never load.
    MCP_CONFIG_FILE="${HOME}/.claude.json"

    echo "════════════════════════════════════════"
    echo "║   DataForSEO Extension - Installer   ║"
    echo "║   For Claude SEO                     ║"
    echo "════════════════════════════════════════"
    echo ""

    # Determine script directory (works from repo or standalone path)
    SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

    # Check if running from repo or standalone
    if [ -f "${SCRIPT_DIR}/skills/seo-dataforseo/SKILL.md" ]; then
        SOURCE_DIR="${SCRIPT_DIR}"
    elif [ -f "${SCRIPT_DIR}/extensions/dataforseo/skills/seo-dataforseo/SKILL.md" ]; then
        SOURCE_DIR="${SCRIPT_DIR}/extensions/dataforseo"
    else
        echo "✗ Cannot find extension source files."
        echo "  Run this script from the claude-seo repo: ./extensions/dataforseo/install.sh"
        exit 1
    fi
    # shellcheck source=extensions/common.sh
    . "${SOURCE_DIR}/../common.sh"

    # Check prerequisites
    ext_find_claude_seo "${SOURCE_DIR}"
    if [ -z "${INSTALL_MODE}" ]; then
        echo "✗ Claude SEO is not installed."
        echo "  Install it first:"
        echo "    git clone --depth 1 --branch v4.0.0 https://github.com/AgriciDaniel/claude-seo.git"
        echo "    bash claude-seo/install.sh"
        exit 1
    fi
    echo "✓ Claude SEO detected"

    if ! command -v node >/dev/null 2>&1; then
        echo "✗ Node.js is required but not installed."
        echo "  Install Node.js 22+: https://nodejs.org/"
        exit 1
    fi

    NODE_VERSION=$(node -v | sed 's/v//' | cut -d. -f1)
    if [ "${NODE_VERSION}" -lt 22 ]; then
        echo "✗ Node.js 22+ required (found v${NODE_VERSION})."
        echo "  Update: https://nodejs.org/"
        exit 1
    fi
    echo "✓ Node.js v$(node -v | sed 's/v//') detected"

    if ! command -v npx >/dev/null 2>&1; then
        echo "✗ npx is required but not found (comes with npm)."
        exit 1
    fi
    echo "✓ npx detected"

    # Prompt for credentials
    echo ""
    echo "DataForSEO API credentials required."
    echo "Sign up at: https://app.dataforseo.com/register"
    echo ""

    read -rp "DataForSEO username (email): " DFSE_USERNAME
    if [ -z "${DFSE_USERNAME}" ]; then
        echo "✗ Username cannot be empty."
        exit 1
    fi

    echo "DataForSEO creates the API password itself. It is not your account password."
    echo "Find it at: https://app.dataforseo.com/api-access"
    read -rsp "DataForSEO API password: " DFSE_PASSWORD
    echo ""
    if [ -z "${DFSE_PASSWORD}" ]; then
        echo "✗ API password cannot be empty."
        exit 1
    fi

    echo ""
    # Merge MCP config into ~/.claude.json
    echo "→ Configuring MCP server..."

    # Credentials travel in the environment (never argv, never interpolated into the source string)
    # and the settings file is written atomically with 0600 permissions.
    CLAUDE_SEO_USERNAME="${DFSE_USERNAME}" CLAUDE_SEO_SECRET="${DFSE_PASSWORD}" python3 -I - "${MCP_CONFIG_FILE}" <<'PY'
import json, os, sys, tempfile

# A linked ~/.claude.json (dotfiles) stays a link: write to its target.
settings_path = os.path.realpath(sys.argv[1])
username = os.environ["CLAUDE_SEO_USERNAME"]
password = os.environ["CLAUDE_SEO_SECRET"]
NAME = 'dataforseo'
PACKAGE = 'dataforseo-mcp-server'
# FIELD_CONFIG_PATH was written by releases up to v3.0.0.
ENV_NAMES = {'DATAFORSEO_USERNAME', 'DATAFORSEO_PASSWORD', 'ENABLED_MODULES', 'FIELD_CONFIG_PATH'}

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
        and isinstance(env, dict) and 'DATAFORSEO_PASSWORD' in env and set(env) <= ENV_NAMES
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

servers['dataforseo'] = {
    'command': 'npx',
    'args': ['-y', 'dataforseo-mcp-server@2.8.10'],
    'env': {
        'DATAFORSEO_USERNAME': username,
        'DATAFORSEO_PASSWORD': password,
        'ENABLED_MODULES': 'SERP,KEYWORDS_DATA,ONPAGE,DATAFORSEO_LABS,BACKLINKS,DOMAIN_ANALYTICS,BUSINESS_DATA,CONTENT_ANALYSIS,AI_OPTIMIZATION',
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

print('  ✓ MCP server configured in ~/.claude.json')
PY

    if [ "${INSTALL_MODE}" = "manual" ]; then
        echo "→ Installing DataForSEO skill and agent..."
        ext_claim "agents/seo-dataforseo.md" "seo-dataforseo"
        ext_claim "skills/seo-dataforseo" "seo-dataforseo"
        mkdir -p "${SKILL_DIR}/references" "${AGENT_DIR}"
        for doc in SKILL.md references/cost-tiers.md references/tool-catalog.md; do
            sed -e 's#"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo"#"$HOME/.claude/skills/seo/scripts/claude-seo"#g' \
                "${SOURCE_DIR}/skills/seo-dataforseo/${doc}" > "${SKILL_DIR}/${doc}"
        done
        sed -e 's#"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo"#"$HOME/.claude/skills/seo/scripts/claude-seo"#g' \
            "${SOURCE_DIR}/agents/seo-dataforseo.md" > "${AGENT_DIR}/seo-dataforseo.md"
        ext_record "seo-dataforseo" "skills/seo-dataforseo" "agents/seo-dataforseo.md"
        # Older releases installed a field config that the pinned server rejects.
        # The entry written above no longer names it, so the old copy can go.
        rm -f "${HOME}/.claude/skills/seo/dataforseo-field-config.json"
    else
        # A copy would call a launcher path that only a manual install has.
        echo "✓ claude-seo plugin detected: its own DataForSEO skill and agent are used, nothing to copy."
        ext_retire_copy "agents/seo-dataforseo.md" "seo-dataforseo"
        ext_retire_copy "skills/seo-dataforseo" "seo-dataforseo"
    fi

    # Pre-warm npm package without starting the MCP server binary.
    echo "→ Pre-downloading dataforseo-mcp-server..."
    npx --yes --package=dataforseo-mcp-server@2.8.10 -- node -e "" >/dev/null 2>&1 || true

    echo ""
    echo "✓ DataForSEO extension installed successfully!"
    echo ""
    echo "Usage:"
    echo "  1. Start Claude Code:  claude"
    echo "  2. Run commands:"
    echo "     /seo dataforseo serp best coffee shops"
    echo "     /seo dataforseo keywords seo tools"
    echo "     /seo dataforseo backlinks example.com"
    echo "     /seo dataforseo ai-mentions your brand"
    echo ""
    echo "All 23 commands: see extensions/dataforseo/README.md"
    echo "To uninstall: ./extensions/dataforseo/uninstall.sh"
}

main "$@"
