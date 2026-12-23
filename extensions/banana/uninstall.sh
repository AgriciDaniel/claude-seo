#!/usr/bin/env bash
set -euo pipefail

main() {
    echo "→ Uninstalling the Banana Image Generation extension..."
    SOURCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" >/dev/null 2>&1 && pwd)"
    # shellcheck source=extensions/common.sh
    . "${SOURCE_DIR}/../common.sh"
    # shellcheck source=extensions/banana/signature.sh
    . "${SOURCE_DIR}/signature.sh"

    # The skill folder also holds the scripts and references of a manual install.
    ext_remove "agents/seo-image-gen.md" "seo-image-gen"
    ext_remove "skills/seo-image-gen" "seo-image-gen"

    # Releases up to v3.0.0 registered an MCP server. Its key is kept.
    python3 "${SOURCE_DIR}/scripts/setup_key.py" --migrate \
        || echo "  ! The old nanobanana-mcp server entry was not checked. See the message above."

    KEY_FILE="${CLAUDE_SEO_PROFILE_DIR:-${HOME}/.config/claude-seo}/banana.json"
    if [ -f "${KEY_FILE}" ]; then
        echo "  Your API key is kept in ${KEY_FILE}. Delete that file if you no longer need it."
    fi
    echo "✓ Banana Image Generation extension uninstalled."
}

main "$@"
