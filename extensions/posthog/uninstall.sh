#!/usr/bin/env bash
set -euo pipefail
SOURCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" >/dev/null 2>&1 && pwd)"
# shellcheck source=extensions/common.sh
. "${SOURCE_DIR}/../common.sh"
# On a plugin install both ship with the plugin and stay; there is no copy here.
ext_remove "agents/seo-posthog.md" "seo-posthog"
ext_remove "skills/seo-posthog" "seo-posthog"
echo "Note: the PostHog MCP server registration was not touched."
echo "Remove it with: claude mcp remove posthog"
