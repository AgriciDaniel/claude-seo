#!/usr/bin/env bash
set -euo pipefail

# Claude SEO Installer
# Wraps everything in main() to prevent partial execution on network failure

main() {
    SKILL_DIR="${HOME}/.claude/skills/seo"
    AGENT_DIR="${HOME}/.claude/agents"
    REPO_URL="https://github.com/AgriciDaniel/claude-seo"
    # Pin to a specific release tag to prevent silent updates from main.
    # This default MUST be bumped on every release. CI guard
    # (tests/test_manifest_consistency.py) enforces this matches plugin.json.
    # Override: CLAUDE_SEO_TAG=main bash install.sh
    REPO_TAG="${CLAUDE_SEO_TAG:-v4.0.0}"

    echo "════════════════════════════════════════"
    echo "║   Claude SEO - Installer             ║"
    echo "║   Claude Code SEO Skill              ║"
    echo "════════════════════════════════════════"
    echo ""

    # Check prerequisites. The runtime launcher performs cross-platform Python
    # resolution and validates the minimum supported version.
    command -v git >/dev/null 2>&1 || { echo "✗ Git is required but not installed."; exit 1; }

    # Clone or update. Download first, so a failed clone leaves ~/.claude untouched.
    TEMP_DIR=$(mktemp -d)
    cleanup() { rm -rf -- "${TEMP_DIR}"; }
    trap cleanup EXIT

    echo "↓ Downloading Claude SEO (${REPO_TAG})..."
    if ! clone_output=$(git clone --depth 1 --branch "${REPO_TAG}" "${REPO_URL}" "${TEMP_DIR}/claude-seo" 2>&1); then
        echo "✗ Could not download ${REPO_URL} at ${REPO_TAG}. Nothing was installed." >&2
        echo "${clone_output}" >&2
        exit 1
    fi

    # Track what this installer owns. A skill or agent with the same name that
    # an earlier claude-seo install did not create belongs to the user, so it is
    # moved to a dated backup folder instead of being overwritten. The manifest
    # also lets uninstall.sh remove only what was installed here.
    MANIFEST_NAME=".claude-seo-manifest"
    OLD_MANIFEST=""
    NEW_MANIFEST="${TEMP_DIR}/manifest"
    : > "${NEW_MANIFEST}"
    BACKUP_DIR="${HOME}/.claude/claude-seo-backup-$(date +%Y%m%d-%H%M%S)"

    # Every skill and agent name that a claude-seo release shipped before this
    # manifest existed (v1.2.0 through v2.7.1). An install made by one of those
    # releases has no manifest, so these names are how it is recognised. This
    # list is frozen: names added by later releases are tracked by the manifest
    # and must not be added here.
    LEGACY_SKILLS=" seo seo-agentic seo-ahrefs seo-audit seo-backlinks seo-bing seo-cluster seo-competitor-pages seo-content seo-content-brief seo-dataforseo seo-drift seo-ecommerce seo-firecrawl seo-flow seo-geo seo-google seo-hreflang seo-image-gen seo-images seo-local seo-maps seo-matomo seo-page seo-plan seo-posthog seo-profound seo-programmatic seo-schema seo-seranking seo-shopify seo-sitemap seo-sxo seo-technical seo-unlighthouse "
    LEGACY_AGENTS=" seo-agentic seo-backlinks seo-cluster seo-content seo-dataforseo seo-drift seo-ecommerce seo-flow seo-geo seo-google seo-image-gen seo-local seo-maps seo-matomo seo-performance seo-posthog seo-schema seo-sitemap seo-sxo seo-technical seo-visual "

    # Print the name: field of a Markdown file's YAML frontmatter.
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

    # True when ~/.claude/skills/seo holds a claude-seo install made before
    # the manifest existed. Every release since v1.2.0 put the orchestrator
    # SKILL.md (name: seo) and scripts/fetch_page.py and scripts/parse_html.py
    # there. A symlink is never ours: this installer only creates real folders.
    LEGACY_INSTALL=0
    if [ -f "${SKILL_DIR}/${MANIFEST_NAME}" ] && [ ! -L "${SKILL_DIR}" ]; then
        OLD_MANIFEST=$(cat "${SKILL_DIR}/${MANIFEST_NAME}")
    elif [ -d "${SKILL_DIR}" ] && [ ! -L "${SKILL_DIR}" ] \
        && [ "$(frontmatter_name "${SKILL_DIR}/SKILL.md")" = "seo" ] \
        && [ -f "${SKILL_DIR}/scripts/fetch_page.py" ] \
        && [ -f "${SKILL_DIR}/scripts/parse_html.py" ]; then
        LEGACY_INSTALL=1
        echo "  Found an earlier Claude SEO install; upgrading it in place."
    fi

    # True when the existing item at $1 (manifest key $2) was put there by an
    # earlier claude-seo install, so it is upgraded in place.
    owned_by_claude_seo() {
        local path="$1" key="$2" name
        [ -L "${path}" ] && return 1
        if grep -qxF -- "${key}" <<< "${OLD_MANIFEST}"; then
            return 0
        fi
        [ "${LEGACY_INSTALL}" -eq 1 ] || return 1
        case "${key}" in
            skills/*)
                name=${key#skills/}
                case "${LEGACY_SKILLS}" in *" ${name} "*) ;; *) return 1 ;; esac
                [ -d "${path}" ] && [ "$(frontmatter_name "${path}/SKILL.md")" = "${name}" ]
                ;;
            agents/*.md)
                name=${key#agents/}
                name=${name%.md}
                case "${LEGACY_AGENTS}" in *" ${name} "*) ;; *) return 1 ;; esac
                [ -f "${path}" ] && [ "$(frontmatter_name "${path}")" = "${name}" ]
                ;;
            *) return 1 ;;
        esac
    }

    claim() {
        # $1: absolute target path, $2: manifest key relative to ~/.claude
        local path="$1" key="$2"
        if grep -qxF -- "${key}" "${NEW_MANIFEST}"; then
            return 0
        fi
        if { [ -e "${path}" ] || [ -L "${path}" ]; } && ! owned_by_claude_seo "${path}" "${key}"; then
            mkdir -p "$(dirname "${BACKUP_DIR}/${key}")"
            mv "${path}" "${BACKUP_DIR}/${key}"
            echo "  Backed up existing ${path} to ${BACKUP_DIR}/${key}"
        fi
        echo "${key}" >> "${NEW_MANIFEST}"
    }

    # Create directories
    claim "${SKILL_DIR}" "skills/seo"
    mkdir -p "${SKILL_DIR}"
    mkdir -p "${AGENT_DIR}"

    # Copy skill files
    echo "→ Installing skill files..."
    cp -r "${TEMP_DIR}/claude-seo/skills/seo/"* "${SKILL_DIR}/"

    # Copy sub-skills
    if [ -d "${TEMP_DIR}/claude-seo/skills" ]; then
        for skill_dir in "${TEMP_DIR}/claude-seo/skills"/*/; do
            skill_name=$(basename "${skill_dir}")
            target="${HOME}/.claude/skills/${skill_name}"
            claim "${target}" "skills/${skill_name}"
            mkdir -p "${target}"
            cp -r "${skill_dir}"* "${target}/"
        done
    fi

    # Copy schema templates
    if [ -d "${TEMP_DIR}/claude-seo/schema" ]; then
        mkdir -p "${SKILL_DIR}/schema"
        cp -r "${TEMP_DIR}/claude-seo/schema/"* "${SKILL_DIR}/schema/"
    fi

    # Copy deterministic data files consumed by bundled scripts such as
    # seo_updates.py. Keep the repository-relative data/ layout intact.
    if [ -d "${TEMP_DIR}/claude-seo/data" ]; then
        mkdir -p "${SKILL_DIR}/data"
        cp -r "${TEMP_DIR}/claude-seo/data/"* "${SKILL_DIR}/data/"
    fi

    # Copy reference docs
    if [ -d "${TEMP_DIR}/claude-seo/pdf" ]; then
        mkdir -p "${SKILL_DIR}/pdf"
        cp -r "${TEMP_DIR}/claude-seo/pdf/"* "${SKILL_DIR}/pdf/"
    fi

    # Copy agents
    echo "→ Installing subagents..."
    for agent_file in "${TEMP_DIR}/claude-seo/agents/"*.md; do
        [ -f "${agent_file}" ] || continue
        agent_name=$(basename "${agent_file}")
        claim "${AGENT_DIR}/${agent_name}" "agents/${agent_name}"
        cp "${agent_file}" "${AGENT_DIR}/${agent_name}"
    done

    # Copy shared scripts
    if [ -d "${TEMP_DIR}/claude-seo/scripts" ]; then
        mkdir -p "${SKILL_DIR}/scripts"
        cp -r "${TEMP_DIR}/claude-seo/scripts/"* "${SKILL_DIR}/scripts/"
    fi

    # Copy the stable runtime launcher. It ships in scripts/ (never a top-level
    # bin/, which hosted marketplaces reject) and resolves runtime.py as a
    # sibling, so the manual layout below already matches the repository layout.
    if [ -f "${TEMP_DIR}/claude-seo/scripts/claude-seo" ]; then
        mkdir -p "${SKILL_DIR}/scripts"
        cp "${TEMP_DIR}/claude-seo/scripts/claude-seo" "${SKILL_DIR}/scripts/claude-seo"
        chmod +x "${SKILL_DIR}/scripts/claude-seo"
    fi

    # Copy hooks
    if [ -d "${TEMP_DIR}/claude-seo/hooks" ]; then
        mkdir -p "${SKILL_DIR}/hooks"
        cp -r "${TEMP_DIR}/claude-seo/hooks/"* "${SKILL_DIR}/hooks/"
        chmod +x "${SKILL_DIR}/hooks/"*.sh 2>/dev/null || true
        chmod +x "${SKILL_DIR}/hooks/"*.py 2>/dev/null || true
        # Manual installs copy hook files only; enforcement loads through the plugin manifest.
        echo "  Note: hook enforcement requires a plugin install (/plugin marketplace add AgriciDaniel/claude-seo, then /plugin install claude-seo@agricidaniel-claude-seo); manual hook copy is best-effort."
    fi

    # Copy extensions (optional add-ons: dataforseo, banana)
    if [ -d "${TEMP_DIR}/claude-seo/extensions" ]; then
        echo "=> Installing extensions..."
        for ext_dir in "${TEMP_DIR}/claude-seo/extensions"/*/; do
            [ -d "${ext_dir}" ] || continue
            ext_name=$(basename "${ext_dir}")
            # Extension skills
            if [ -d "${ext_dir}skills" ]; then
                for ext_skill in "${ext_dir}skills"/*/; do
                    [ -d "${ext_skill}" ] || continue
                    ext_skill_name=$(basename "${ext_skill}")
                    target="${HOME}/.claude/skills/${ext_skill_name}"
                    claim "${target}" "skills/${ext_skill_name}"
                    mkdir -p "${target}"
                    cp -r "${ext_skill}"* "${target}/"
                done
            fi
            # Extension agents
            if [ -d "${ext_dir}agents" ]; then
                for agent_file in "${ext_dir}agents/"*.md; do
                    [ -f "${agent_file}" ] || continue
                    agent_name=$(basename "${agent_file}")
                    claim "${AGENT_DIR}/${agent_name}" "agents/${agent_name}"
                    cp "${agent_file}" "${AGENT_DIR}/${agent_name}"
                done
            fi
            # Extension references
            if [ -d "${ext_dir}references" ]; then
                mkdir -p "${SKILL_DIR}/extensions/${ext_name}/references"
                cp -r "${ext_dir}references/"* "${SKILL_DIR}/extensions/${ext_name}/references/"
            fi
            # Extension scripts
            if [ -d "${ext_dir}scripts" ]; then
                mkdir -p "${SKILL_DIR}/extensions/${ext_name}/scripts"
                cp -r "${ext_dir}scripts/"* "${SKILL_DIR}/extensions/${ext_name}/scripts/"
            fi
        done
    fi

    # Copying over an earlier install leaves the files this release no longer
    # ships. Delete each one whose text a release shipped; keep a changed one.
    retired_list="${TEMP_DIR}/claude-seo/data/retired-files.txt"
    if [ -f "${retired_list}" ]; then
        removed_files=0
        while read -r key blobs; do
            case "${key}" in skills/*) ;; *) continue ;; esac
            path="${HOME}/.claude/${key}"
            [ -f "${path}" ] && [ ! -L "${path}" ] || continue
            blob=$(git hash-object --no-filters -- "${path}" 2>/dev/null || true)
            case " ${blobs} " in
                *" ${blob:0:12} "*)
                    rm -f -- "${path}"
                    rmdir -- "$(dirname "${path}")" 2>/dev/null || true
                    removed_files=$((removed_files + 1))
                    ;;
                *) echo "  Left in place (changed since it was installed, no longer used): ${path}" ;;
            esac
        done < "${retired_list}"
        [ "${removed_files}" -eq 0 ] || echo "  Removed ${removed_files} file(s) of an older release that are no longer used."
    fi

    # Keep the earlier manifest's entries that are still on disk but that this
    # release no longer ships, so uninstall.sh can still remove them.
    if [ -n "${OLD_MANIFEST}" ]; then
        while IFS= read -r key; do
            if [[ "${key}" =~ ^skills/seo-[A-Za-z0-9_-]+$ ]]; then
                [ -d "${HOME}/.claude/${key}" ] && [ ! -L "${HOME}/.claude/${key}" ] || continue
            elif [[ "${key}" =~ ^agents/seo-[A-Za-z0-9_-]+\.md$ ]]; then
                [ -f "${HOME}/.claude/${key}" ] && [ ! -L "${HOME}/.claude/${key}" ] || continue
            else
                continue
            fi
            grep -qxF -- "${key}" "${NEW_MANIFEST}" || echo "${key}" >> "${NEW_MANIFEST}"
        done <<< "${OLD_MANIFEST}"
    fi

    # An install from before the manifest can hold skills and agents that this
    # release no longer ships. Record those too, or uninstall.sh would leave them.
    if [ "${LEGACY_INSTALL}" -eq 1 ]; then
        for key in $(printf 'skills/%s ' ${LEGACY_SKILLS}; printf 'agents/%s.md ' ${LEGACY_AGENTS}); do
            if owned_by_claude_seo "${HOME}/.claude/${key}" "${key}" && ! grep -qxF -- "${key}" "${NEW_MANIFEST}"; then
                echo "${key}" >> "${NEW_MANIFEST}"
            fi
        done
    fi

    # Record what this install owns, for the next install and for uninstall.sh.
    cp "${NEW_MANIFEST}" "${SKILL_DIR}/${MANIFEST_NAME}"
    if [ -d "${BACKUP_DIR}" ]; then
        echo "  Your own files that shared a name with Claude SEO are in ${BACKUP_DIR}"
    fi

    # Copy requirements.txt to skill dir so users can retry later
    cp "${TEMP_DIR}/claude-seo/requirements.txt" "${SKILL_DIR}/requirements.txt" 2>/dev/null || true
    cp "${TEMP_DIR}/claude-seo/.claude-plugin/plugin.json" "${SKILL_DIR}/runtime-plugin.json" 2>/dev/null || true

    # Manual installs have no ${CLAUDE_PLUGIN_ROOT}, so rewrite the canonical
    # launcher token to the absolute installed path. Rewrite only exact files
    # copied from this checkout during this install. The substitution is
    # idempotent: it consumes the plugin-root token, so a second pass matches
    # nothing. In a POSIX basic regular expression "$" is literal unless it ends
    # the expression, so ${CLAUDE_PLUGIN_ROOT} needs no escaping here.
    # Reference paths are opened with the Read tool, which does not expand
    # variables, so ${CLAUDE_PLUGIN_ROOT}/skills/ becomes the absolute path.
    skills_root_esc=$(printf '%s' "${HOME}/.claude/skills/" | sed 's/[#&\\]/\\&/g')
    rewrite_doc() {
        local doc="$1" temp_doc
        temp_doc="${doc}.claude-seo-tmp"
        sed -e "s#\${CLAUDE_PLUGIN_ROOT}/skills/#${skills_root_esc}#g" \
            -e 's#"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run#"$HOME/.claude/skills/seo/scripts/claude-seo" run#g' \
            -e 's#"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" setup#"$HOME/.claude/skills/seo/scripts/claude-seo" setup#g' \
            -e 's#"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" doctor#"$HOME/.claude/skills/seo/scripts/claude-seo" doctor#g' \
            "${doc}" > "${temp_doc}"
        mv "${temp_doc}" "${doc}"
    }
    for source_root in "${TEMP_DIR}/claude-seo/skills"/*; do
        [ -d "${source_root}" ] || continue
        skill_name=$(basename "${source_root}")
        while IFS= read -r -d '' source_doc; do
            relative_doc=${source_doc#"${source_root}/"}
            doc="${HOME}/.claude/skills/${skill_name}/${relative_doc}"
            [ -f "${doc}" ] && rewrite_doc "${doc}"
        done < <(find "${source_root}" -type f -name '*.md' -print0)
    done
    for source_root in "${TEMP_DIR}/claude-seo/extensions"/*/skills/*; do
        [ -d "${source_root}" ] || continue
        skill_name=$(basename "${source_root}")
        while IFS= read -r -d '' source_doc; do
            relative_doc=${source_doc#"${source_root}/"}
            doc="${HOME}/.claude/skills/${skill_name}/${relative_doc}"
            [ -f "${doc}" ] && rewrite_doc "${doc}"
        done < <(find "${source_root}" -type f -name '*.md' -print0)
    done
    for source_root in "${TEMP_DIR}/claude-seo/extensions"/*/references; do
        [ -d "${source_root}" ] || continue
        ext_name=$(basename "$(dirname "${source_root}")")
        while IFS= read -r -d '' source_doc; do
            relative_doc=${source_doc#"${source_root}/"}
            doc="${SKILL_DIR}/extensions/${ext_name}/references/${relative_doc}"
            [ -f "${doc}" ] && rewrite_doc "${doc}"
        done < <(find "${source_root}" -type f -name '*.md' -print0)
    done
    for source_doc in "${TEMP_DIR}/claude-seo/agents"/*.md "${TEMP_DIR}/claude-seo/extensions"/*/agents/*.md; do
        [ -f "${source_doc}" ] || continue
        doc="${AGENT_DIR}/$(basename "${source_doc}")"
        [ -f "${doc}" ] && rewrite_doc "${doc}"
    done

    echo "→ Creating isolated Python runtime..."
    set +e
    "${SKILL_DIR}/scripts/claude-seo" setup
    runtime_status=$?
    set -e
    if [ "${runtime_status}" -ne 0 ] && [ "${runtime_status}" -ne 10 ]; then
        echo "✗ Core Python runtime setup failed. Installation is incomplete." >&2
        exit 1
    elif [ "${runtime_status}" -eq 10 ]; then
        echo "⚠ Core runtime installed, but Chromium setup is incomplete." >&2
    fi

    echo ""
    echo "✓ Claude SEO installed successfully!"
    echo ""
    echo "Usage:"
    echo "  1. Start Claude Code:  claude"
    echo "  2. Run commands:       /seo audit https://example.com"
    echo ""
    echo "Python deps location: ${SKILL_DIR}/requirements.txt"
    echo "To uninstall: git clone --depth 1 --branch ${REPO_TAG} ${REPO_URL}.git && bash claude-seo/uninstall.sh"
}

main "$@"
