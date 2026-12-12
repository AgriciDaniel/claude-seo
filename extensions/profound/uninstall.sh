#!/usr/bin/env bash
set -euo pipefail
SKILL_DIR="${HOME}/.claude/skills/seo-profound"
EXT_DIR="${HOME}/.claude/skills/seo/extensions/profound"
CONFIG_DIR="${CLAUDE_SEO_PROFILE_DIR:-${HOME}/.config/claude-seo}"
CONFIG_JSON="${CONFIG_DIR}/profound.json"
SETTINGS_JSON="${HOME}/.claude/settings.json"
[ -d "${SKILL_DIR}" ] && rm -rf "${SKILL_DIR}" && echo "✓ Removed ${SKILL_DIR}"
[ -d "${EXT_DIR}" ] && rm -rf "${EXT_DIR}" && echo "✓ Removed ${EXT_DIR}"
[ -f "${CONFIG_JSON}" ] && rm -f "${CONFIG_JSON}" && echo "✓ Removed ${CONFIG_JSON}"
if [ -f "${SETTINGS_JSON}" ]; then
  python3 - "${SETTINGS_JSON}" <<'PY'
import json, os, sys, tempfile

path = sys.argv[1]
try:
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
except (OSError, ValueError):
    sys.exit(0)
if isinstance(data, dict) and isinstance(data.get("env"), dict) and "PROFOUND_API_KEY" in data["env"]:
    data["env"].pop("PROFOUND_API_KEY")
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path) or ".", prefix=".settings.", suffix=".json")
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
    print("✓ Cleared legacy env.PROFOUND_API_KEY")
PY
fi
