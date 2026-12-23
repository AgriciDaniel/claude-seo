#!/usr/bin/env bash
set -euo pipefail
SOURCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" >/dev/null 2>&1 && pwd)"
# shellcheck source=extensions/common.sh
. "${SOURCE_DIR}/../common.sh"
SETTINGS_JSON="${HOME}/.claude/settings.json"
CONFIG_JSON="${HOME}/.config/claude-seo/matomo.json"
ext_remove "agents/seo-matomo.md" "seo-matomo"
ext_remove "skills/seo-matomo" "seo-matomo"
if [ -n "${CLAUDE_SEO_PROFILE_DIR:-}" ]; then
    echo "CLAUDE_SEO_PROFILE_DIR is set: kept ${CONFIG_JSON}."
else
    [ -f "${CONFIG_JSON}" ] && rm -f "${CONFIG_JSON}" && echo "✓ Removed ${CONFIG_JSON}"
fi
# Installers before v2.4.0 put the token in settings.json env. Clear it there
# too, so an upgrade-then-uninstall does not leave the old copy behind.
if [ -f "${SETTINGS_JSON}" ]; then
    python3 -I - "${SETTINGS_JSON}" <<'PY'
import json, os, sys, tempfile
# A linked settings.json (dotfiles) stays a link: write to its target.
path = os.path.realpath(sys.argv[1])
try:
    with open(path) as fh:
        data = json.load(fh)
except (OSError, json.JSONDecodeError):
    sys.exit(0)
env = data.get("env", {})
removed = []
for k in ("MATOMO_URL", "MATOMO_API_TOKEN", "MATOMO_TOKEN",
          "MATOMO_SITE_ID", "MATOMO_IDSITE"):
    if k in env:
        env.pop(k)
        removed.append(k)
if removed:
    directory = os.path.dirname(path) or "."
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".settings.", suffix=".json")
    try:
        os.fchmod(fd, 0o600)
    except (AttributeError, OSError):
        pass
    try:
        with os.fdopen(fd, "w") as fh:
            json.dump(data, fh, indent=2)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    print("Cleared " + ", ".join(removed) + " from " + path)
PY
fi

echo "Note: matomo.json copies in CLAUDE_SEO_PROFILE_DIR profiles were not"
echo "touched; remove them by hand."
echo "Note: CLAUDE_SEO_LOCAL_TARGETS, if you set it for a private instance,"
echo "is your own environment setting and was not touched."
