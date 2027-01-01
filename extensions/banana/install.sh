#!/usr/bin/env bash
set -euo pipefail

# Banana Image Generation Extension Installer for Claude SEO.
#
# Stores the Google AI API key for the bundled image scripts and removes the
# nanobanana-mcp server that releases up to v3.0.0 registered (its models were
# shut down). Plugin installs already ship the skill, the agent and the scripts,
# so nothing is copied there.

main() {
    SKILL_DIR="${HOME}/.claude/skills/seo-image-gen"
    AGENT_DIR="${HOME}/.claude/agents"

    echo "════════════════════════════════════════"
    echo "║  Banana Image Gen - SEO Extension    ║"
    echo "║  For Claude SEO                      ║"
    echo "════════════════════════════════════════"
    echo ""

    SOURCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" >/dev/null 2>&1 && pwd)"
    REFERENCES_DIR="${SOURCE_DIR}/../../skills/seo-image-gen/references"
    if [ ! -f "${SOURCE_DIR}/skills/seo-image-gen/SKILL.md" ] || [ ! -d "${REFERENCES_DIR}" ]; then
        echo "✗ Cannot find the extension source files."
        echo "  Run this script from the claude-seo repo: ./extensions/banana/install.sh"
        exit 1
    fi
    # shellcheck source=extensions/common.sh
    . "${SOURCE_DIR}/../common.sh"
    # shellcheck source=extensions/banana/signature.sh
    . "${SOURCE_DIR}/signature.sh"

    ext_find_claude_seo "${SOURCE_DIR}"
    if [ -z "${INSTALL_MODE}" ]; then
        echo "✗ Claude SEO is not installed. Install it first."
        exit 1
    fi
    echo "✓ Claude SEO detected (${INSTALL_MODE} install)"
    command -v python3 >/dev/null 2>&1 || { echo "✗ Python 3 is required."; exit 1; }

    echo "→ Looking for the old nanobanana-mcp server..."
    python3 "${SOURCE_DIR}/scripts/setup_key.py" --migrate

    if ! python3 "${SOURCE_DIR}/scripts/setup_key.py" --check; then
        echo ""
        echo "Image generation needs a Google AI API key: https://aistudio.google.com/apikey"
        echo "The key is free to create. Images are not: the project needs billing enabled."
        read -rsp "Google AI API key (Enter to skip): " API_KEY || true
        echo ""
        if [ -n "${API_KEY:-}" ]; then
            # printf is a shell builtin, so the key is in no process list.
            printf '%s' "${API_KEY}" | python3 "${SOURCE_DIR}/scripts/setup_key.py" --key-stdin
        else
            echo "  Skipped. Set GOOGLE_AI_API_KEY or run this installer again before you make images."
        fi
    fi

    if [ "${INSTALL_MODE}" = "manual" ]; then
        echo "→ Installing the seo-image-gen skill, agent, scripts and references..."
        ext_claim "agents/seo-image-gen.md" "seo-image-gen"
        ext_claim "skills/seo-image-gen" "seo-image-gen"
        mkdir -p "${SKILL_DIR}/scripts" "${SKILL_DIR}/references" "${AGENT_DIR}"
        # Files of older releases that nothing uses now.
        rm -f "${SKILL_DIR}/scripts/setup_mcp.py" "${SKILL_DIR}/scripts/validate_setup.py" \
            "${SKILL_DIR}/references/mcp-tools.md"
        cp "${SOURCE_DIR}/scripts/"*.py "${SKILL_DIR}/scripts/"
        # A manual install has no ${CLAUDE_PLUGIN_ROOT}, so the launcher token
        # becomes the installed path. "$" is literal inside a basic regex.
        # References become absolute paths; \, # and & are special in a replacement.
        skills_root_esc="$(printf '%s' "${HOME}/.claude/skills/" | sed -e 's/[\\&#]/\\&/g')"
        for source_doc in "${SOURCE_DIR}/skills/seo-image-gen/SKILL.md" "${REFERENCES_DIR}/"*.md \
            "${SOURCE_DIR}/agents/seo-image-gen.md"; do
            case "${source_doc}" in
                */references/*) target="${SKILL_DIR}/references/$(basename "${source_doc}")" ;;
                */agents/*) target="${AGENT_DIR}/seo-image-gen.md" ;;
                *) target="${SKILL_DIR}/SKILL.md" ;;
            esac
            sed -e 's#"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo"#"$HOME/.claude/skills/seo/scripts/claude-seo"#g' \
                -e "s#\${CLAUDE_PLUGIN_ROOT}/skills/#${skills_root_esc}#g" \
                "${source_doc}" > "${target}"
        done
        ext_record "seo-image-gen" "skills/seo-image-gen" "agents/seo-image-gen.md"
    else
        echo "✓ claude-seo plugin detected: its own skill, agent and scripts are used, nothing to copy."
    fi

    echo ""
    echo "✓ Banana Image Generation extension is ready."
    echo ""
    echo "In Claude Code:"
    echo "     /seo image-gen og \"Professional SaaS dashboard\""
    echo "     /seo image-gen hero \"Dramatic sunset over city skyline\""
    echo "Every paid image needs your approval first. Docs: extensions/banana/README.md"
    echo "To uninstall: ./extensions/banana/uninstall.sh"
}

main "$@"
