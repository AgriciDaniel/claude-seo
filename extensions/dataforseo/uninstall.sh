#!/usr/bin/env bash
set -euo pipefail

main() {
    echo "→ Uninstalling DataForSEO extension..."
    SOURCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" >/dev/null 2>&1 && pwd)"
    # shellcheck source=extensions/common.sh
    . "${SOURCE_DIR}/../common.sh"

    ext_remove "agents/seo-dataforseo.md" "seo-dataforseo"
    ext_remove "skills/seo-dataforseo" "seo-dataforseo"

    # Field config that releases up to v3.0.0 installed
    rm -f "${HOME}/.claude/skills/seo/dataforseo-field-config.json"

    ext_remove_mcp dataforseo dataforseo-mcp-server \
        DATAFORSEO_PASSWORD DATAFORSEO_USERNAME ENABLED_MODULES FIELD_CONFIG_PATH

    echo "✓ DataForSEO extension uninstalled."
}

main "$@"
