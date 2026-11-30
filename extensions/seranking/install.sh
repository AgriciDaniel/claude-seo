#!/usr/bin/env bash
# Claude SEO: SE Ranking extension installer.
#
# Stores the SE Ranking API key in ~/.config/claude-seo/seranking.json
# (0600, atomic) rather than ~/.claude/settings.json.
#
# Plugin installs copy the personal skill wrapper into ~/.claude/skills/seo-seranking
# (rewriting the launcher to the detected plugin root) when top-level skills/seo-seranking
# is not bundled in the plugin. Manual installs (~/.claude/skills/seo) copy the skill
# with its launcher path rewritten and install scripts/seranking_auth.py.
#
# SE Ranking's strength for v2: AI Share-of-Voice tracking across
# ChatGPT, Gemini, Perplexity, AI Overviews, and AI Mode. The gap
# analysis ranks this as the highest-impact new extension because no
# other vendor offers a single MCP/API surface for all 5 AI platforms.
#
# Prereq: SE Ranking API key. Get one at https://seranking.com/api
set -euo pipefail

main() {
    SKILL_DIR="${HOME}/.claude/skills"
    CONFIG_DIR="${CLAUDE_SEO_PROFILE_DIR:-${HOME}/.config/claude-seo}"
    CONFIG_JSON="${CONFIG_DIR}/seranking.json"

    echo "════════════════════════════════════════"
    echo "║ Claude SEO: SE Ranking extension     ║"
    echo "════════════════════════════════════════"

    command -v python3 >/dev/null 2>&1 || { echo "✗ Python 3 required."; exit 1; }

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
        if [ -f "${PLUGIN_ROOT}/skills/seo-seranking/SKILL.md" ]; then
            echo "✓ claude-seo plugin detected (bundled seo-seranking skill): storing keys only."
        else
            echo "✓ claude-seo plugin detected: installing personal seo-seranking skill and storing keys."
        fi
    fi

    read -rsp "SE Ranking API key: " SR_KEY
    echo
    [ -z "${SR_KEY//[[:space:]]/}" ] && { echo "✗ No key provided."; exit 1; }

    if [ "${INSTALL_MODE}" = "manual" ]; then
        # Same rewrite the main installer applies: a copied personal skill has
        # no ${CLAUDE_PLUGIN_ROOT}, so the launcher token becomes the absolute
        # manual-install path. In a basic regular expression "$" is literal
        # unless it ends the expression, so the token needs no escaping.
        mkdir -p "${SKILL_DIR}/seo-seranking/scripts"
        mkdir -p "${SKILL_DIR}/seo/extensions/seranking/scripts"
        sed -e 's#"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo"#"$HOME/.claude/skills/seo/scripts/claude-seo"#g' \
            "${SOURCE_DIR}/skills/seo-seranking/SKILL.md" > "${SKILL_DIR}/seo-seranking/SKILL.md"
        cp "${SOURCE_DIR}/scripts/seranking_auth.py" "${SKILL_DIR}/seo-seranking/scripts/seranking_auth.py"
        cp "${SOURCE_DIR}/scripts/seranking_auth.py" "${SKILL_DIR}/seo/extensions/seranking/scripts/seranking_auth.py"
        echo "✓ Installed skill: ${SKILL_DIR}/seo-seranking/SKILL.md"
    elif [ ! -f "${PLUGIN_ROOT}/skills/seo-seranking/SKILL.md" ]; then
        # Plugin discovery only loads <plugin_root>/skills/*/SKILL.md. Because
        # seo-seranking is not mirrored into top-level skills/, install a personal
        # skill copy with its launcher rewritten to the detected plugin root.
        mkdir -p "${SKILL_DIR}/seo-seranking/scripts"
        python3 - "${SOURCE_DIR}/skills/seo-seranking/SKILL.md" "${SKILL_DIR}/seo-seranking/SKILL.md" "${PLUGIN_ROOT}/scripts/claude-seo" <<'PY'
import sys
src, dst, launcher = sys.argv[1], sys.argv[2], sys.argv[3]
with open(src, "r", encoding="utf-8") as fh:
    text = fh.read()
text = text.replace('"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo"', f'"{launcher}"')
with open(dst, "w", encoding="utf-8") as fh:
    fh.write(text)
PY
        cp "${SOURCE_DIR}/scripts/seranking_auth.py" "${SKILL_DIR}/seo-seranking/scripts/seranking_auth.py"
        echo "✓ Installed skill: ${SKILL_DIR}/seo-seranking/SKILL.md"
    fi

    # Credentials go to ~/.config/claude-seo/seranking.json (0600, atomic),
    # never into ~/.claude/settings.json. SERANKING_API_KEY env var still overrides.
    mkdir -p "$(dirname "${CONFIG_JSON}")"
    CLAUDE_SEO_SECRET="${SR_KEY}" python3 - "${CONFIG_JSON}" <<'PY'
import json, os, sys, tempfile

path = sys.argv[1]
key = os.environ.get("CLAUDE_SEO_SECRET", "").strip()
if not key:
    sys.exit("✗ No key provided.")
data = {}
if os.path.exists(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except json.JSONDecodeError:
        sys.exit(f"✗ {path} is not valid JSON. Nothing was changed; fix it and rerun.")
data["SERANKING_API_KEY"] = key
os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path) or ".", prefix=".seranking.", suffix=".json")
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
print(f"✓ Wrote SE Ranking credentials to {path} (0600)")
PY

    echo
    echo "Done. Credentials are stored in ${CONFIG_JSON} (SERANKING_API_KEY env var still overrides)."
    echo "Try: /seo seranking ai-visibility brandname"
    echo "Full docs: extensions/seranking/docs/SERANKING-SETUP.md"
}

main "$@"
