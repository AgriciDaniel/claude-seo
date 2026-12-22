#!/usr/bin/env bash
# Claude SEO: Unlighthouse extension installer.
#
# Wraps the existing scripts/unlighthouse_run.py into a discoverable
# seo-unlighthouse skill. No API keys: Unlighthouse is fully local,
# MIT-licensed, runs on top of Lighthouse via npx.
set -euo pipefail

main() {
    SKILL_DIR="${HOME}/.claude/skills"
    SEO_SKILL_DIR="${SKILL_DIR}/seo"

    echo "════════════════════════════════════════"
    echo "║   Claude SEO: Unlighthouse            ║"
    echo "════════════════════════════════════════"

    command -v python3 >/dev/null 2>&1 || { echo "✗ Python 3 required."; exit 1; }
    command -v node    >/dev/null 2>&1 || { echo "✗ Node.js 22+ required."; exit 1; }
    NODE_VERSION=$(node -v | sed 's/v//' | cut -d. -f1)
    if [ "${NODE_VERSION}" -lt 22 ]; then
        echo "✗ Node.js 22+ required (found v${NODE_VERSION})."
        echo "  Update: https://nodejs.org/"
        exit 1
    fi
    command -v npx     >/dev/null 2>&1 || { echo "✗ Node 22+ / npx required."; exit 1; }

    SOURCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" >/dev/null 2>&1 && pwd)"
    # The plugin does not ship this skill, and a copy has no ${CLAUDE_PLUGIN_ROOT}
    # to find the plugin's launcher with, so a plugin install is refused.
    if [ ! -d "${SEO_SKILL_DIR}" ]; then
        echo "✗ The Unlighthouse extension needs a script install of Claude SEO (${SEO_SKILL_DIR})."
        echo "  Its skill cannot run the scripts of a plugin install. Nothing was installed."
        echo "  To make a script install, run install.sh of claude-seo. See docs/INSTALLATION.md."
        exit 1
    fi

    echo "→ Pre-warming unlighthouse..."
    npx --yes --package=unlighthouse@0.13.5 unlighthouse-ci --help >/dev/null 2>&1 || true

    # shellcheck source=extensions/common.sh
    . "${SOURCE_DIR}/../common.sh"
    ext_claim "skills/seo-unlighthouse" "seo-unlighthouse"
    mkdir -p "${SKILL_DIR}/seo-unlighthouse"
    sed -e 's#"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo"#"$HOME/.claude/skills/seo/scripts/claude-seo"#g' \
        "${SOURCE_DIR}/skills/seo-unlighthouse/SKILL.md" > "${SKILL_DIR}/seo-unlighthouse/SKILL.md"
    ext_record "seo-unlighthouse" "skills/seo-unlighthouse"
    echo "✓ Installed skill: ${SKILL_DIR}/seo-unlighthouse"
    echo "Done. Try: /seo unlighthouse https://example.com"
}
main "$@"
