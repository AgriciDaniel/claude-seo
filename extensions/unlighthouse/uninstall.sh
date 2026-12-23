#!/usr/bin/env bash
set -euo pipefail
SOURCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" >/dev/null 2>&1 && pwd)"
# shellcheck source=extensions/common.sh
. "${SOURCE_DIR}/../common.sh"
ext_remove "skills/seo-unlighthouse" "seo-unlighthouse"
echo "Done. (Nothing to remove from settings.json: Unlighthouse has no keys.)"
