#!/usr/bin/env bash
set -euo pipefail

rm -rf "${HOME}/.claude/skills/seo-queryscope"
if command -v claude >/dev/null 2>&1; then
  claude mcp remove queryscope || true
fi
echo "Removed seo-queryscope skill and QueryScope MCP registration."
