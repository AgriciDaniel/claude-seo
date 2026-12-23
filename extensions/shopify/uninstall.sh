#!/usr/bin/env bash
set -euo pipefail
SOURCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" >/dev/null 2>&1 && pwd)"
# shellcheck source=extensions/common.sh
. "${SOURCE_DIR}/../common.sh"
# On a plugin install the skill ships with the plugin and stays; there is no copy here.
ext_remove "skills/seo-shopify" "seo-shopify"
echo "Done. (Nothing to remove from settings.json; the credential lives in your project's .shopify-env, which was not touched.)"
