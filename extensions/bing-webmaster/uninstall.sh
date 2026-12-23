#!/usr/bin/env bash
set -euo pipefail
SOURCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" >/dev/null 2>&1 && pwd)"
# shellcheck source=extensions/common.sh
. "${SOURCE_DIR}/../common.sh"
CONFIG_DIR="${CLAUDE_SEO_PROFILE_DIR:-${HOME}/.config/claude-seo}"
CONFIG_JSON="${CONFIG_DIR}/bing-webmaster.json"
SETTINGS_JSON="${HOME}/.claude/settings.json"
ext_remove "skills/seo-bing" "seo-bing"
[ -f "${CONFIG_JSON}" ] && rm -f "${CONFIG_JSON}" && echo "✓ Removed ${CONFIG_JSON}"
if [ -f "${SETTINGS_JSON}" ]; then
  python3 -I - "${SETTINGS_JSON}" <<'PY'
import json, os, sys, tempfile

# A linked settings.json (dotfiles) stays a link: write to its target.
path = os.path.realpath(sys.argv[1])
try:
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
except (OSError, ValueError):
    sys.exit(0)
env = data.get("env") if isinstance(data, dict) else None
removed = []
if isinstance(env, dict):
    for k in ("BING_WEBMASTER_API_KEY", "INDEXNOW_KEY", "INDEXNOW_KEY_LOCATION"):
        if k in env:
            env.pop(k)
            removed.append(k)
if removed:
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
    print(f"✓ Cleared legacy {', '.join(removed)}")
PY
fi
