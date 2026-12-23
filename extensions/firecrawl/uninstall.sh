#!/usr/bin/env bash
set -euo pipefail

echo "Removing Firecrawl extension..."
SOURCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" >/dev/null 2>&1 && pwd)"
# shellcheck source=extensions/common.sh
. "${SOURCE_DIR}/../common.sh"

ext_remove "skills/seo-firecrawl" "seo-firecrawl"
ext_remove_mcp firecrawl-mcp firecrawl-mcp FIRECRAWL_API_KEY

echo ""
echo "v Firecrawl extension uninstalled."
echo "  Core Claude SEO skills are unchanged."
