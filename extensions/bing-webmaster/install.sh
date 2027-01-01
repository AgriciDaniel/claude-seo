#!/usr/bin/env bash
# Claude SEO: Bing Webmaster + IndexNow extension installer.
#
# Stores the Bing Webmaster Tools API key + IndexNow host key in
# ~/.config/claude-seo/bing-webmaster.json (0600, atomic) for the seo-bing
# skill, which wraps scripts/bing_webmaster.py and scripts/indexnow_submit.py.
# Credentials are kept out of ~/.claude/settings.json.
#
# Plugin installs already ship the skill (skills/seo-bing), so only the keys
# are stored. Manual installs (~/.claude/skills/seo) also get the skill copied
# with its launcher path rewritten, because they have no ${CLAUDE_PLUGIN_ROOT}.
#
# Microsoft Copilot citations are fed by the Bing index, making this the
# canonical extension for "AI search visibility outside Google".
set -euo pipefail

main() {
    SKILL_DIR="${HOME}/.claude/skills"

    echo "════════════════════════════════════════"
    echo "║ Claude SEO: Bing Webmaster + IndexNow ║"
    echo "════════════════════════════════════════"

    command -v python3 >/dev/null 2>&1 || { echo "✗ Python 3 required."; exit 1; }

    CONFIG_DIR="${CLAUDE_SEO_PROFILE_DIR:-${HOME}/.config/claude-seo}"
    CONFIG_DIR="$(python3 -I -c 'import os, sys; print(os.path.expanduser(sys.argv[1]))' "$CONFIG_DIR")"
    CONFIG_JSON="${CONFIG_DIR}/bing-webmaster.json"

    SOURCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" >/dev/null 2>&1 && pwd)"

    # Support both manual (~/.claude/skills/seo) and marketplace
    # (plugin install -> ${CLAUDE_PLUGIN_ROOT}, or ~/.claude/plugins/cache/.../skills/seo)
    # installations. A plugin install never populates ~/.claude/skills/seo, so that
    # check alone would always abort; check the plugin locations too before failing.
    INSTALL_MODE=""
    PLUGIN_ROOT=""
    if [ -d "${SKILL_DIR}/seo" ]; then
        INSTALL_MODE="manual"
    elif [ -n "${CLAUDE_PLUGIN_ROOT:-}" ] && [ -d "${CLAUDE_PLUGIN_ROOT}/skills/seo" ]; then
        INSTALL_MODE="plugin"; PLUGIN_ROOT="${CLAUDE_PLUGIN_ROOT}"
    else
        _OWN_ROOT="$(cd "${SOURCE_DIR}/../.." >/dev/null 2>&1 && pwd || true)"
        if [ -n "${_OWN_ROOT}" ] && [ -d "${_OWN_ROOT}/skills/seo" ] && [ -f "${_OWN_ROOT}/.claude-plugin/plugin.json" ]; then
            INSTALL_MODE="plugin"; PLUGIN_ROOT="${_OWN_ROOT}"
        else
            _GLOB_MATCH=$(ls -d "${HOME}/.claude/plugins/cache/"*/claude-seo/*/skills/seo 2>/dev/null | tail -n1 || true)
            if [ -n "${_GLOB_MATCH}" ] && [ -d "${_GLOB_MATCH}" ]; then
                INSTALL_MODE="plugin"; PLUGIN_ROOT="$(cd "${_GLOB_MATCH}/../.." >/dev/null 2>&1 && pwd)"
            fi
        fi
    fi
    if [ -z "${INSTALL_MODE}" ]; then
        echo "✗ claude-seo base not installed (no plugin install and no ~/.claude/skills/seo)."
        exit 1
    fi
    if [ "${INSTALL_MODE}" = "plugin" ]; then
        echo "✓ claude-seo plugin detected: storing keys only."
        if [ ! -f "${PLUGIN_ROOT}/skills/seo-bing/SKILL.md" ]; then
            echo "! This plugin version does not ship the seo-bing skill yet."
            echo "  Update the claude-seo plugin, then /seo bing will load."
        fi
    fi

    read -rsp "Bing Webmaster Tools API key (https://www.bing.com/webmasters/api): " BING_KEY
    echo
    read -rp  "IndexNow host key (8 to 128 letters, digits or dashes; you'll publish this at /<key>.txt): " INDEXNOW_KEY
    read -rp  "IndexNow keyLocation URL (https://example.com/<key>.txt): " INDEXNOW_LOC

    [ -z "${BING_KEY}" ] && [ -z "${INDEXNOW_KEY}" ] && {
        echo "✗ Provide at least one of: Bing API key, IndexNow key."; exit 1;
    }

    if [ "${INSTALL_MODE}" = "manual" ]; then
        # Same rewrite the main installer applies: a copied personal skill has
        # no ${CLAUDE_PLUGIN_ROOT}, so the launcher token becomes the absolute
        # manual-install path. In a basic regular expression "$" is literal
        # unless it ends the expression, so the token needs no escaping.
        # Reference paths are opened with the Read tool, which expands no
        # variables, so they get the absolute path.
        # shellcheck source=extensions/common.sh
        . "${SOURCE_DIR}/../common.sh"
        ext_claim "skills/seo-bing" "seo-bing"
        mkdir -p "${SKILL_DIR}/seo-bing"
        skills_root_esc=$(printf '%s' "${SKILL_DIR}/" | sed 's/[#&\\]/\\&/g')
        sed -e "s#\${CLAUDE_PLUGIN_ROOT}/skills/#${skills_root_esc}#g" \
            -e 's#"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo"#"$HOME/.claude/skills/seo/scripts/claude-seo"#g' \
            "${SOURCE_DIR}/skills/seo-bing/SKILL.md" > "${SKILL_DIR}/seo-bing/SKILL.md"
        ext_record "seo-bing" "skills/seo-bing"
        echo "✓ Installed skill: ${SKILL_DIR}/seo-bing/SKILL.md"
    fi

    # Credentials go to ~/.config/claude-seo/bing-webmaster.json (0600, atomic)
    # rather than ~/.claude/settings.json. Env vars BING_WEBMASTER_API_KEY,
    # INDEXNOW_KEY, and INDEXNOW_KEY_LOCATION still take precedence when set.
    mkdir -p "$(dirname "${CONFIG_JSON}")"

    CLAUDE_SEO_SECRET="${BING_KEY}" CLAUDE_SEO_INDEXNOW_KEY="${INDEXNOW_KEY}" python3 -I - "${CONFIG_JSON}" "${INDEXNOW_LOC}" <<'PY'
import json, os, sys, tempfile

path = sys.argv[1]
idx_loc = sys.argv[2] if len(sys.argv) > 2 else ""
bing = os.environ.get("CLAUDE_SEO_SECRET", "")
idx_key = os.environ.get("CLAUDE_SEO_INDEXNOW_KEY", "")
data = {}
if os.path.exists(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except json.JSONDecodeError:
        sys.exit(f"✗ {path} is not valid JSON. Nothing was changed; fix it and rerun.")
if bing:
    data["BING_WEBMASTER_API_KEY"] = bing
if idx_key:
    data["INDEXNOW_KEY"] = idx_key
if idx_loc:
    data["INDEXNOW_KEY_LOCATION"] = idx_loc
os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path) or ".", prefix=".bing-webmaster.", suffix=".json")
try:
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
except BaseException:
    try:
        os.unlink(tmp)
    except OSError:
        pass
    raise
print(f"✓ Wrote Bing + IndexNow credentials to {path} (0600)")
PY

    echo
    echo "Done. Credentials are stored in ${CONFIG_JSON} (env vars override the file)."
    echo "Verify that your IndexNow key is published:"
    echo "  /seo bing verify-indexnow --host example.com"
}
main "$@"
