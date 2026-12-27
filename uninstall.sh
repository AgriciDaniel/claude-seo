#!/usr/bin/env bash
# claude-seo manual-install uninstaller (Unix / macOS / Linux)
#
# Removes the orchestrator skill (~/.claude/skills/seo), its sub-skills and its
# sub-agents.
#
# install.sh records every skill and agent it installs in
# ~/.claude/skills/seo/.claude-seo-manifest. When that manifest exists, only the
# entries it lists are removed, so a seo-* skill or agent you wrote yourself is
# left alone. Installs made before the manifest existed fall back to removing
# only the skills and agents those releases shipped, each when its frontmatter
# name matches its folder or file name. Any other seo-* item is left in place.
#
# Plugin-install users should use Claude Code's own command instead:
#   /plugin uninstall claude-seo@agricidaniel-claude-seo
#   /plugin marketplace remove agricidaniel-claude-seo
set -euo pipefail

CLAUDE_DIR="${HOME}/.claude"
SKILL_DIR="${CLAUDE_DIR}/skills"
AGENT_DIR="${CLAUDE_DIR}/agents"
MANIFEST="${SKILL_DIR}/seo/.claude-seo-manifest"

# Every skill and agent name that a claude-seo release shipped before the
# manifest existed (v1.2.0 through v2.7.1). Frozen, and kept identical to the
# lists in install.sh (tests/test_install_manifest.py checks both copies).
LEGACY_SKILLS=" seo seo-agentic seo-ahrefs seo-audit seo-backlinks seo-bing seo-cluster seo-competitor-pages seo-content seo-content-brief seo-dataforseo seo-drift seo-ecommerce seo-firecrawl seo-flow seo-geo seo-google seo-hreflang seo-image-gen seo-images seo-local seo-maps seo-matomo seo-page seo-plan seo-posthog seo-profound seo-programmatic seo-schema seo-seranking seo-shopify seo-sitemap seo-sxo seo-technical seo-unlighthouse "
LEGACY_AGENTS=" seo-agentic seo-backlinks seo-cluster seo-content seo-dataforseo seo-drift seo-ecommerce seo-flow seo-geo seo-google seo-image-gen seo-local seo-maps seo-matomo seo-performance seo-posthog seo-schema seo-sitemap seo-sxo seo-technical seo-visual "

# True when $2 is one of the space-separated names in $1.
is_legacy_name() {
    case "$1" in *" $2 "*) return 0 ;; *) return 1 ;; esac
}

# Print the name: field of a Markdown file's YAML frontmatter (same as install.sh).
frontmatter_name() {
    [ -f "$1" ] || return 0
    awk '
        NR == 1 { sub(/\r$/, ""); if ($0 != "---") exit; next }
        { sub(/\r$/, "") }
        $0 == "---" { exit }
        /^name:/ {
            sub(/^name:[ \t]*/, ""); sub(/[ \t]+$/, "")
            gsub(/^["\047]|["\047]$/, "")
            print; exit
        }
    ' "$1"
}

main() {
    echo "→ Uninstalling Claude SEO..."

    local removed_skills=0
    local removed_agents=0

    if [ -f "${MANIFEST}" ]; then
        # Read the whole manifest first: it lives inside skills/seo, which is
        # one of the entries removed below.
        local entries
        entries=$(cat "${MANIFEST}")
        local key path
        while IFS= read -r key; do
            key="${key%$'\r'}"
            # Accept only the exact shapes install.sh writes, so a damaged or
            # edited manifest can never point rm outside these folders.
            if [ -n "${key}" ] && [ -L "${CLAUDE_DIR}/${key}" ]; then
                # install.sh creates real folders and files, so a link is yours.
                echo "  Left in place (not installed by Claude SEO): ${CLAUDE_DIR}/${key}"
            elif [[ "${key}" =~ ^skills/seo(-[A-Za-z0-9_-]+)?$ ]]; then
                path="${CLAUDE_DIR}/${key}"
                if [ -d "${path}" ]; then
                    rm -rf "${path}"
                    echo "  Removed: ${path}"
                    removed_skills=$((removed_skills + 1))
                fi
            elif [[ "${key}" =~ ^agents/seo-[A-Za-z0-9_-]+\.md$ ]]; then
                path="${CLAUDE_DIR}/${key}"
                if [ -f "${path}" ]; then
                    rm -f "${path}"
                    echo "  Removed: ${path}"
                    removed_agents=$((removed_agents + 1))
                fi
            elif [ -n "${key}" ]; then
                echo "  Skipped unexpected manifest entry: ${key}"
            fi
        done <<< "${entries}"
    else
        # An install made by v2.7.1 or earlier has no manifest. Remove only the
        # skills and agents those releases shipped, and only when the item is a
        # real folder or file whose frontmatter name matches, so a seo-* skill
        # or agent you wrote yourself is left alone.
        echo "  No install manifest found (older install); removing the skills and agents Claude SEO shipped."

        # Allow empty globs to expand to nothing rather than the literal pattern
        shopt -s nullglob

        local skill_path agent_path name
        for skill_path in "${SKILL_DIR}/seo" "${SKILL_DIR}"/seo-*; do
            { [ -e "${skill_path}" ] || [ -L "${skill_path}" ]; } || continue
            name=$(basename "${skill_path}")
            if [ ! -L "${skill_path}" ] && [ -d "${skill_path}" ] \
                && is_legacy_name "${LEGACY_SKILLS}" "${name}" \
                && [ "$(frontmatter_name "${skill_path}/SKILL.md")" = "${name}" ]; then
                rm -rf "${skill_path}"
                echo "  Removed: ${skill_path}"
                removed_skills=$((removed_skills + 1))
            else
                echo "  Left in place (not installed by Claude SEO): ${skill_path}"
            fi
        done

        for agent_path in "${AGENT_DIR}"/seo-*.md; do
            name=$(basename "${agent_path}" .md)
            if [ ! -L "${agent_path}" ] && [ -f "${agent_path}" ] \
                && is_legacy_name "${LEGACY_AGENTS}" "${name}" \
                && [ "$(frontmatter_name "${agent_path}")" = "${name}" ]; then
                rm -f "${agent_path}"
                echo "  Removed: ${agent_path}"
                removed_agents=$((removed_agents + 1))
            else
                echo "  Left in place (not installed by Claude SEO): ${agent_path}"
            fi
        done

        shopt -u nullglob
    fi

    if [ "${removed_skills}" -eq 0 ] && [ "${removed_agents}" -eq 0 ]; then
        echo "  Nothing to remove. Claude SEO does not appear to be installed."
        echo "  If you installed via /plugin install, run /plugin uninstall instead."
        return 0
    fi

    echo "✓ Claude SEO uninstalled (${removed_skills} skill dirs, ${removed_agents} agent files)."
}

main "$@"
